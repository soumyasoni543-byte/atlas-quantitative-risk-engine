param([string]$Workbook = "reports/atlas-demo.xlsx")
$ErrorActionPreference = "Stop"
$file = (Resolve-Path -LiteralPath $Workbook).Path
$excel = New-Object -ComObject Excel.Application
try {
    $excel.DisplayAlerts = $false
    $book = $excel.Workbooks.Open($file, 0, $true)
    try {
        $excel.CalculateFullRebuild()
        $checks = $book.Worksheets.Item("Checks")
        $last = $checks.UsedRange.Row + $checks.UsedRange.Rows.Count - 1
        $values = $checks.Range("C6:D$last").Value2
        $wealthError = 0.0
        $attributionError = 0.0
        for ($row = 1; $row -le $values.GetLength(0); $row++) {
            $wealth = $values.GetValue($row, 1)
            $attribution = $values.GetValue($row, 2)
            if ($wealth -isnot [double] -or $attribution -isnot [double]) {
                throw "Non-numeric calculated reconciliation at row $row."
            }
            $wealthError = [Math]::Max($wealthError, [Math]::Abs($wealth))
            $attributionError = [Math]::Max($attributionError, [Math]::Abs($attribution))
        }
        if ($wealthError -gt 0.000001 -or $attributionError -gt 0.0000000001) {
            throw "Native Excel reconciliation failed."
        }
        Write-Output ("Excel {0}, {1} rows, max wealth error {2:g6} USD, max attribution error {3:g6}" -f
            $excel.Version, $values.GetLength(0), $wealthError, $attributionError)
    }
    finally {
        $book.Close($false)
    }
}
finally {
    $excel.Quit()
}
