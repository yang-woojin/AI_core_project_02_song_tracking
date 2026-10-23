param([string]$InputDirectory, [string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$inputRoot = [System.IO.Path]::GetFullPath($InputDirectory)
$outputRoot = [System.IO.Path]::GetFullPath($OutputDirectory)
[System.IO.Directory]::CreateDirectory($outputRoot) | Out-Null
$wordApp = $null
try {
    $wordApp = New-Object -ComObject Word.Application
    $wordApp.Visible = $false
    $wordApp.DisplayAlerts = 0
    $wordApp.AutomationSecurity = 3
    $wordApp.Options.UpdateLinksAtOpen = $false
    foreach ($inputFile in Get-ChildItem -LiteralPath $inputRoot -Filter '*.docx') {
        $document = $null
        try {
            $document = $wordApp.Documents.Open($inputFile.FullName, $false, $true)
            $document.Repaginate()
            $pdfPath = [System.IO.Path]::Combine($outputRoot, $inputFile.BaseName + '.pdf')
            $document.ExportAsFixedFormat($pdfPath, 17)
            Write-Output ($inputFile.Name + ': ' + $document.ComputeStatistics(2) + ' pages')
        } finally {
            if ($null -ne $document) {
                $document.Close(0)
                [System.Runtime.InteropServices.Marshal]::ReleaseComObject($document) | Out-Null
            }
        }
    }
} finally {
    if ($null -ne $wordApp) {
        $wordApp.Quit()
        [System.Runtime.InteropServices.Marshal]::ReleaseComObject($wordApp) | Out-Null
    }
}
