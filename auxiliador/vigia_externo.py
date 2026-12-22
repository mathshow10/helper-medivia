"""Vigia externo (Fase 2, desligado por padrão): reabre o painel se ele cair ou travar.

O Vigia que roda dentro do painel não consegue se salvar se o próprio painel morrer. Este script é outro
processo, simples, que só olha o arquivo de batimento que o Vigia grava em `logs\\vigia_batimento.json` e,
se o painel sumiu ou travou, abre `pythonw painel.py` de novo (o painel religa o que estava ligado, usando
`painel_ligadas` que o Vigia mantém no config).

Só age com `vigia_reabrir_painel` ligado no config.json (o padrão é desligado). Não faz nada em rede, não
mexe no jogo, não aperta tecla nem clica.

Quando age:
- o processo do painel sumiu e a saída não foi limpa (fechar o painel pelo X é saída limpa: não reabre);
- o batimento está velho (mais de 90 s): o painel inteiro parou de responder;
- o Vigia diz que a janela do painel não responde (`ui_ok` falso) há `vigia_travado_s` segundos.
Só age depois de ver a mesma situação em duas olhadas separadas por 30 s, não age logo depois de o PC
dormir e não abre se o mutex do painel mostra que ele está aberto. Limites: no máximo 3 reaberturas por hora; depois de reabrir espera 2 min antes de olhar de novo; só mata
um processo se a linha de comando dele tiver `painel.py` (nunca mata outro Python); se o Vigia foi
desligado no painel (`vigia_ativo` falso) não faz nada.

Uso (de dentro de auxiliador\\):
    python vigia_externo.py                    fica olhando (deixe numa janela ou agende no Windows)
    python vigia_externo.py --uma-vez          olha uma vez e sai
    python vigia_externo.py --simular          nunca mata nem abre nada: só diz o que faria (para testar)
    --batimento ARQ --config ARQ --painel ARQ  trocam os arquivos (testes)
"""
import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BATIMENTO = RAIZ / "logs" / "vigia_batimento.json"
CONFIG = Path(os.environ.get("AUXILIADOR_CONFIG") or RAIZ / "config.json")
NOME_TRAVA = "Local\\HelperMedivia_VigiaExterno"
VELHO_S = 90.0            # batimento mais velho que isso = painel parado
IDADE_MAX_S = 24 * 3600   # batimento de mais de um dia é de outra época: não reabre
MAX_HORA = 3
ESPERA_APOS_ABRIR = 120.0
CONFIRMAR_S = 30.0         # a mesma situação precisa aparecer em duas olhadas separadas por isso
INTERVALO = 15.0


# ---------------------------------------------------------------- decisão (pura)
def decidir(b, agora, vivo, travado_s=120.0, ui_ruim_desde=None):
    """-> (acao, motivo). acao: "nada" | "abrir" (painel sumiu) | "matar_e_abrir" (painel parado).
    `b`: o dict do batimento (ou None); `agora`: time.time(); `vivo`: o pid do batimento é um processo
    com painel.py na linha de comando; `ui_ruim_desde`: epoch da primeira vez que viu ui_ok falso."""
    if not isinstance(b, dict):
        return "nada", "sem batimento"
    if b.get("saida_limpa"):
        return "nada", "o painel foi fechado normalmente"
    if not b.get("vigia_ativo", True):
        return "nada", "o Vigia está desligado no painel"
    t = b.get("t")
    if not isinstance(t, (int, float)) or agora - t > IDADE_MAX_S:
        return "nada", "batimento antigo demais"
    if not vivo:
        return "abrir", "o painel não está mais rodando (e não foi fechado normalmente)"
    if agora - t > VELHO_S:
        return "matar_e_abrir", f"o painel parou de dar sinal há {int(agora - t)} s"
    if b.get("ui_ok") is False and ui_ruim_desde is not None and agora - ui_ruim_desde >= travado_s:
        return "matar_e_abrir", f"a janela do painel não responde há {int(agora - ui_ruim_desde)} s"
    return "nada", "painel bem"


def pode_reabrir(horas, agora, maximo=MAX_HORA):
    """Poda `horas` (epoch das reaberturas) e diz se ainda cabe uma na última hora."""
    horas[:] = [t for t in horas if agora - t < 3600]
    return len(horas) < maximo


CONSULTA_FALHOU = object()   # linha_de_comando não conseguiu perguntar (diferente de "processo não existe")


def eh_painel(linha, painel=None):
    """True se a linha de comando é a do painel (e não de qualquer Python). Com `painel` (caminho do
    painel.py), um caminho completo na linha tem de ser o mesmo; o `pythonw painel.py` do .bat (relativo)
    também vale, porque o painel foi aberto dentro da pasta dele."""
    if not isinstance(linha, str) or not linha:
        return False
    texto = linha.replace("\\", "/").lower()
    if "painel.py" not in texto:
        return False
    if painel is None:
        return True
    alvo = str(Path(painel)).replace("\\", "/").lower()
    for parte in texto.replace('"', " ").split():
        if parte.endswith("painel.py"):
            return parte == "painel.py" or "/" not in parte or parte == alvo
    return True


def mutex_vivo(nome="Local\\HelperMedivia_Auxiliador"):
    """True se o painel (que segura esse mutex enquanto está aberto) está rodando."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenMutexW.restype = ctypes.c_void_p
        k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k32.OpenMutexW(0x00100000, False, nome)   # SYNCHRONIZE
        if h:
            k32.CloseHandle(h)
            return True
    except (OSError, AttributeError):
        pass
    return False


# ---------------------------------------------------------------- sistema
def linha_de_comando(pid):
    """Linha de comando do processo `pid`; None se ele não existe; CONSULTA_FALHOU se não deu para perguntar."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
           f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return CONSULTA_FALHOU
    if r.returncode != 0:
        return CONSULTA_FALHOU
    texto = r.stdout.decode("utf-8", "replace").strip()
    return texto or None


def matar(pid, painel=None):
    """Encerra só esse pid (taskkill /PID), depois de conferir a linha de comando."""
    if not eh_painel(linha_de_comando(pid), painel):
        return False
    subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, timeout=20)
    return True


def abrir(painel):
    """pythonw painel.py solto do terminal. O mutex do painel garante uma cópia só."""
    painel = Path(painel)
    exe = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(exe if exe.exists() else "pythonw"), str(painel)], cwd=str(painel.parent),
                     close_fds=True,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def unica_copia():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    unica_copia.trava = k32.CreateMutexW(None, False, NOME_TRAVA)
    return ctypes.get_last_error() != 183


def ler_json(arq):
    try:
        return json.loads(Path(arq).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- laço
class Externo:
    def __init__(self, batimento, config, painel, simular=False, falar=print,
                 consultar=linha_de_comando, fazer_matar=None, fazer_abrir=abrir, vivo_mutex=mutex_vivo,
                 esperar=time.sleep, confirmar_s=CONFIRMAR_S, intervalo=INTERVALO):
        self.batimento, self.config, self.painel = Path(batimento), Path(config), Path(painel)
        self.simular = simular
        self.falar = falar
        self.consultar, self.fazer_abrir, self.vivo_mutex = consultar, fazer_abrir, vivo_mutex
        self.fazer_matar = fazer_matar or (lambda pid: matar(pid, self.painel))
        self.esperar = esperar
        self.confirmar_s = confirmar_s
        self.intervalo = intervalo
        self.horas = []              # reaberturas feitas (epoch)
        self.ultima_reabertura = 0.0
        self.ui_ruim_desde = None
        self.proxima = 0.0
        self.pendente = None         # (acao, t do batimento) visto na olhada anterior
        self.pendente_desde = 0.0
        self.ultima_olhada = None

    def _recomecar(self):
        self.pendente = None
        self.ui_ruim_desde = None

    def olhar(self, agora=None):
        """Uma olhada. Devolve a ação tomada ("nada", "abrir", "matar_e_abrir") ou "desligado"."""
        agora = time.time() if agora is None else agora
        gap = None if self.ultima_olhada is None else agora - self.ultima_olhada
        self.ultima_olhada = agora
        cfg = ler_json(self.config) or {}
        if not cfg.get("vigia_reabrir_painel", False):
            self._recomecar()
            return "desligado"
        if gap is not None and gap > 2 * self.intervalo:
            self._recomecar()       # o PC dormiu (ou este laço ficou parado): os dados velhos não valem
            return "nada"
        if agora < self.proxima:
            return "nada"
        b = ler_json(self.batimento)
        if isinstance(b, dict) and isinstance(b.get("t"), (int, float)) and b["t"] <= self.ultima_reabertura:
            return "nada"           # batimento anterior à última reabertura: o painel novo ainda não deu sinal
        if isinstance(b, dict) and b.get("ui_ok") is False:
            if self.ui_ruim_desde is None:
                self.ui_ruim_desde = agora
        else:
            self.ui_ruim_desde = None
        linha = None
        if isinstance(b, dict) and b.get("pid") is not None:
            linha = self.consultar(b["pid"])
            if linha is CONSULTA_FALHOU:
                return "nada"       # não deu para perguntar: não conclui que o painel sumiu
        travado_s = float(cfg.get("vigia_travado_s", 120) or 120)
        acao, motivo = decidir(b, agora, eh_painel(linha, self.painel), travado_s, self.ui_ruim_desde)
        if acao == "nada":
            self.pendente = None
            return "nada"
        if acao == "abrir" and self.vivo_mutex():
            self.falar("[vigia_externo] o pid do batimento sumiu, mas o painel está aberto (mutex): não abro outro")
            return "nada"
        # confirma em duas olhadas separadas por pelo menos 30 s, com o mesmo batimento
        if self.confirmar_s > 0:
            marca = (acao, b.get("t"))
            if self.pendente != marca:
                self.pendente, self.pendente_desde = marca, agora
                return "nada"
            if agora - self.pendente_desde < self.confirmar_s:
                return "nada"
        if not pode_reabrir(self.horas, agora):
            self.falar(f"[vigia_externo] {motivo}, mas já reabri {MAX_HORA}x na última hora: não reabro mais")
            return "nada"
        self.falar(f"[vigia_externo] {motivo}: {'(simulação) ' if self.simular else ''}"
                   f"{'matando o painel e ' if acao == 'matar_e_abrir' else ''}abrindo o painel")
        if not self.simular:
            if acao == "matar_e_abrir":
                if not self.fazer_matar(b["pid"]):
                    self.falar("[vigia_externo] o pid não é o painel (sem painel.py na linha de comando): não mato")
                    self.proxima = agora + ESPERA_APOS_ABRIR
                    self._recomecar()
                    return "nada"
                for _ in range(30):     # espera o processo morrer antes de abrir outro
                    if self.consultar(b["pid"]) is None:
                        break
                    self.esperar(0.5)
                else:
                    self.falar("[vigia_externo] o painel não morreu em 15 s: não abro outro")
                    self.proxima = agora + ESPERA_APOS_ABRIR
                    self._recomecar()
                    return "nada"
                if self.vivo_mutex():
                    self.falar("[vigia_externo] o painel ainda aparece aberto (mutex): não abro outro")
                    self.proxima = agora + ESPERA_APOS_ABRIR
                    self._recomecar()
                    return "nada"
            self.fazer_abrir(self.painel)
        self.horas.append(agora)
        self.ultima_reabertura = agora
        self.proxima = agora + ESPERA_APOS_ABRIR
        self._recomecar()
        return acao


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--uma-vez", action="store_true", help="olha uma vez e sai")
    ap.add_argument("--simular", action="store_true", help="não mata nem abre nada, só diz o que faria")
    ap.add_argument("--batimento", default=str(BATIMENTO))
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--painel", default=str(RAIZ / "painel.py"))
    args = ap.parse_args(argv)
    # --uma-vez não tem como esperar a segunda olhada: pula a confirmação (use com --simular para testar)
    ext = Externo(args.batimento, args.config, args.painel, simular=args.simular,
                  confirmar_s=0.0 if args.uma_vez else CONFIRMAR_S)
    if args.uma_vez:
        print(f"resultado: {ext.olhar()}")
        return 0
    if not unica_copia():
        print("o vigia_externo já está rodando")
        return 1
    print("vigia_externo rodando (só age com vigia_reabrir_painel ligado no config). Ctrl+C para sair.")
    while True:
        ext.olhar()
        time.sleep(INTERVALO)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
