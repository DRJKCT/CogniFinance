# Independent reviewer test run (rev-slice3) for Slice 3c card t_2cgitpao.
# Logs only under _gate_tmp/slice3c/review/. Sandbox env workaround as 3a/3b.
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$out  = Join-Path $root '_gate_tmp\slice3c\review'
$py   = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe'
Set-Location $root
$env:TMP = Join-Path $root '_gate_tmp\s1tmp'
$env:TEMP = $env:TMP
$env:PYTHONPATH = Join-Path $root '_gate_tmp\compat'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_API = 'pyside6'

$status = Join-Path $out 'status.txt'
"START $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -FilePath $status -Encoding utf8
"python=$py" | Out-File -Append -FilePath $status -Encoding utf8
"TMP=$env:TMP PYTHONPATH=$env:PYTHONPATH QT_QPA_PLATFORM=$env:QT_QPA_PLATFORM QT_API=$env:QT_API" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test/test_model_extract.py -q 2>&1 | Out-File -FilePath (Join-Path $out 'test_model_extract.log') -Encoding utf8
$e0 = $LASTEXITCODE
"test_model_extract exit=$e0 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest "test/test_model_extract.py::test_system_prompt_worked_example_obeys_the_one_letter_per_word_rule" -q 2>&1 | Out-File -FilePath (Join-Path $out 'new_regression_test.log') -Encoding utf8
$e0b = $LASTEXITCODE
"new_regression_test exit=$e0b end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

$model = @(
  'test/test_model_extract.py','test/test_model_runtime.py','test/test_statement_challenge.py',
  'test/test_auto_row_source.py','test/test_statement_eval.py','test/test_statement_corpus.py',
  'test/test_row_source.py','test/test_worksheet.py','test/test_import_worksheet_dialog.py',
  'test/test_import_manager_pdf_worksheet.py'
)
& $py -m pytest @model -q 2>&1 | Out-File -FilePath (Join-Path $out 'focused_model.log') -Encoding utf8
$e1 = $LASTEXITCODE
"model_focused exit=$e1 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test -q --ignore=test/ui 2>&1 | Out-File -FilePath (Join-Path $out 'gate1.log') -Encoding utf8
$e2 = $LASTEXITCODE
"gate1 exit=$e2 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test/ui -q 2>&1 | Out-File -FilePath (Join-Path $out 'gate2.log') -Encoding utf8
$e3 = $LASTEXITCODE
"gate2 exit=$e3 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

"ALL DONE extract=$e0 newtest=$e0b model=$e1 gate1=$e2 gate2=$e3 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
