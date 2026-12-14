param([string]$InputPath,[string]$OutputPath,[string]$Language='ru',[switch]$Languages)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
if($Languages){
 $result=@([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object {$_.LanguageTag})
 [IO.File]::WriteAllText($OutputPath,(ConvertTo-Json -InputObject $result -Compress),[Text.UTF8Encoding]::new($false));exit
}
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$asTask=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'} | Select-Object -First 1
function Await($Operation,[Type]$ResultType){
 $task=$asTask.MakeGenericMethod($ResultType).Invoke($null,@($Operation));$task.Wait();return $task.Result
}
$file=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($InputPath)) ([Windows.Storage.StorageFile])
$stream=Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try{
 $decoder=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
 $bitmap=Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
 try{
  $engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($Language))
  if(!$engine){throw "Language pack unavailable: $Language"}
  $ocr=Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $lines=@(foreach($line in $ocr.Lines){
   $words=@(foreach($word in $line.Words){$r=$word.BoundingRect;[pscustomobject]@{text=$word.Text;x=$r.X;y=$r.Y;width=$r.Width;height=$r.Height}})
   if($words.Count){
    $left=($words|Measure-Object x -Minimum).Minimum;$top=($words|Measure-Object y -Minimum).Minimum
    $right=($words|ForEach-Object {$_.x+$_.width}|Measure-Object -Maximum).Maximum
    $bottom=($words|ForEach-Object {$_.y+$_.height}|Measure-Object -Maximum).Maximum
    @{text=$line.Text;x=$left;y=$top;width=$right-$left;height=$bottom-$top;words=$words}
   }
  })
  $value=@{success=$true;lines=$lines;language=$Language}
  [IO.File]::WriteAllText($OutputPath,($value|ConvertTo-Json -Depth 8 -Compress),[Text.UTF8Encoding]::new($false))
 }finally{$bitmap.Dispose()}
}finally{$stream.Dispose()}
