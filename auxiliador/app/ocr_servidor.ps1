# OCR do Windows num processo só: lê pedidos da entrada, um por linha ("0|1 <caminho em base64>"),
# e responde uma linha "OK <texto em base64>" ou "ERR <mensagem em base64>". Usado por ocr_windows.py.
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait() | Out-Null; $task.Result }
function B64([string]$s) { [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($s)) }
$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
while ($true) {
    $linha = [Console]::In.ReadLine()
    if ($linha -eq $null -or $linha -eq 'sair') { break }
    $partes = $linha.Split(' ', 2)
    $stream = $null
    try {
        $path = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($partes[1]))
        $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
        $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        if ($partes[0] -eq '1') { $txt = ($res.Lines | ForEach-Object { $_.Text }) -join "`n" } else { $txt = $res.Text }
        [Console]::Out.WriteLine('OK ' + (B64 ([string]$txt)))
    } catch {
        [Console]::Out.WriteLine('ERR ' + (B64 $_.Exception.Message))
    } finally {
        if ($stream -ne $null) { $stream.Dispose() }
    }
    [Console]::Out.Flush()
}
