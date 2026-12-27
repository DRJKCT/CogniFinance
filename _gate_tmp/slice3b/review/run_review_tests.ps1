# Independent reviewer test run (rev-slice3) for Slice 3b card t_q93ntajp.
# Logs only under _gate_tmp/slice3b/review/.
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$out  = Join-Path $root '_gate_tmp\slice3b\review'
$py   = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe'
Set-Location $root
$env:TMP = Join-Path $root '_gate_tmp\s1tmp'
$env:TEMP = $env:TMP
$env:PYTHONPATH = Join-Path $root '_gate_tmp\compat'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_API = 'pyside6'

$status = Join-Path $out 'status.txt'
"START $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -FilePath $status -Encoding utf8

& $py -m pytest test/test_auto_row_source.py -q 2>&1 | Out-File -FilePath (Join-Path $out 'dev_auto_row_source.log') -Encoding utf8
$e0 = $LASTEXITCODE
"dev_auto_row_source exit=$e0 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest "test/test_auto_row_source.py::test_app_path_16_document_regression_with_the_model_enabled" -q 2>&1 | Out-File -FilePath (Join-Path $out 'app_path_16.log') -Encoding utf8
$e0b = $LASTEXITCODE
"app_path_16 exit=$e0b end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

$model = @(
  'test/test_model_extract.py','test/test_model_runtime.py','test/test_statement_challenge.py',
  'test/test_auto_row_source.py','test/test_statement_eval.py','test/test_statement_corpus.py',
  'test/test_row_source.py','test/test_worksheet.py','test/test_import_worksheet_dialog.py',
  'test/test_import_manager_pdf_worksheet.py'
)
& $py -m pytest @model -q 2>&1 | Out-File -FilePath (Join-Path $out 'focused_model.log') -Encoding utf8
$e1 = $LASTEXITCODE
"model_focused exit=$e1 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

$b1 = @(
  'test/test_positional_extract.py','test/test_auto_row_source.py','test/test_statement_templates.py',
  'test/test_import_rules_base_currency.py','test/test_statement_eval.py','test/test_worksheet.py',
  'test/test_import_worksheet_dialog.py','test/test_import_run_log.py','test/test_row_source.py',
  'test/test_parser_integration.py','test/test_parser_census.py'
)
& $py -m pytest @b1 -q 2>&1 | Out-File -FilePath (Join-Path $out 'focused_2b1.log') -Encoding utf8
$e2 = $LASTEXITCODE
"2b1_focused exit=$e2 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

$b2 = @(
  'test/test_auto_row_source.py','test/test_row_source.py','test/test_import_manager_pdf_worksheet.py',
  'test/test_p1_import_correctness.py','test/test_pdf_import_ids.py'
)
& $py -m pytest @b2 -q 2>&1 | Out-File -FilePath (Join-Path $out 'focused_2b2.log') -Encoding utf8
$e3 = $LASTEXITCODE
"2b2_focused exit=$e3 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test -q --ignore=test/ui 2>&1 | Out-File -FilePath (Join-Path $out 'gate1.log') -Encoding utf8
$e4 = $LASTEXITCODE
"gate1 exit=$e4 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test/ui -q 2>&1 | Out-File -FilePath (Join-Path $out 'gate2.log') -Encoding utf8
$e5 = $LASTEXITCODE
"gate2 exit=$e5 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

"ALL DONE dev=$e0 app16=$e0b model=$e1 2b1=$e2 2b2=$e3 gate1=$e4 gate2=$e5 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
