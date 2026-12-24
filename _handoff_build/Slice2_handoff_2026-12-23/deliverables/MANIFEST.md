# Slice 2 deliverables manifest (final, 2026-12-23)

Copy `deliverables/files/` over the project root, preserving relative paths. The primary workspace has no usable `.git` (empty stub), so no diff exists; these are full copies. 18 new files, 13 modified files. The four files modified in 2a and again in 2b-1/2b-2 (`parser_integration.py`, `worksheet.py`, `test_parser_integration.py`, `Changelog.md`) are included at their final state only.

| Status | Repo-relative path | Bytes | SHA-256 | Source mtime |
|---|---|---|---|---|
| new | `statement_corpus.py` | 60437 | dc76f9decbc77a9cc54e26c6a203eff706603b509da7f46654cbc31b298d7e2d | 2026-12-21 12:11 |
| new | `statement_eval.py` | 68337 | 4e3f94454e9901d4256454b9b8d1ff8a8e27591226408f64d83a6e8e07f4f7ec | 2026-12-23 20:19 |
| new | `statement_templates.py` | 27264 | 159562f285a3c1303108503afb9068c595b122a089cd1e495a71ddf35261a385 | 2026-12-23 20:08 |
| new | `positional_extract.py` | 43678 | eeaf01334d73ad8dab5bf964345d8c259586c74b94de18d7164a8595ce118bb6 | 2026-12-23 20:14 |
| new | `docs/statement_corpus.md` | 18975 | bf4dc0ec15df4b65a11e78f753fcfb3d691e5e84a8b95069646a27ead2151b13 | 2026-12-21 12:14 |
| new | `statement_template_data/shipped/cibc_credit_card.json` | 909 | 356c0a0e51e63217ede14eb1b74c525188900abe5850f1dde0af2b21fa21f1ea | 2026-12-23 20:07 |
| new | `statement_template_data/shipped/tangerine_bank.json` | 806 | 043f94fec8708809686ff4249794798623626719fd0a6bd39bdd7cabb6a661c3 | 2026-12-23 20:07 |
| new | `statement_template_data/shipped/tangerine_credit_card.json` | 913 | 0b74cfe2db5a410b63bebeadf1ba9a8468010376fc0c78fe98701cafb4d3aef4 | 2026-12-23 20:07 |
| new | `statement_template_data/shipped/cr_dr_bank.json` | 700 | 3e7bdc5778e44ae818d955292b73d9425f8cb0e0dc5f9b2d3b420f05ea13c984 | 2026-12-23 20:07 |
| new | `statement_template_data/shipped/european_comma_bank.json` | 769 | 3d6055f6ebe19ccd2e8a2dfede858df8b46ada4e6ebd023040e1e8d86b00f9bf | 2026-12-23 20:07 |
| new | `statement_template_data/shipped/generic_bank_columns.json` | 852 | 90e82be522b2205747515151bf3703022b5884d7d477ade4f47863aaf10d716c | 2026-12-23 20:07 |
| new | `statement_template_data/shipped/generic_credit_card_columns.json` | 839 | 58bcf127edb68bf44504e9ef2a216d6dab076dd1b5662d4c43efcbf73d0417ee | 2026-12-23 20:07 |
| new | `test/test_statement_corpus.py` | 38977 | eb89c11a8670bdde24c865715bef886ef7b1d758d240a1e88e660f558e8906de | 2026-12-21 12:28 |
| new | `test/test_statement_eval.py` | 113330 | 813c3665b015c97d02b20dfeb5572539d78d2e8d22ff71cf1a77815566de3243 | 2026-12-23 20:22 |
| new | `test/test_positional_extract.py` | 57874 | eb70b0897cc8d0f2986bc9d7e8036f88c40e4713bd2b7936aeb8c3f5e928bacb | 2026-12-23 20:17 |
| new | `test/test_auto_row_source.py` | 53506 | 399f9c5bf709607c25c306a0b5729e3d5d1d6736171209f49f487bac4ad86493 | 2026-12-23 21:27 |
| new | `test/test_statement_templates.py` | 39378 | 793bba5bb496cbb11bc3ba14ff3b57766dff3e42b3aae66e14f8ed8718dc1e05 | 2026-12-23 20:08 |
| new | `test/test_import_rules_base_currency.py` | 8284 | 599ab2e6b5b116d48cf3383ac6692575166e5fcbf3da35f95c8fd13b736793ca | 2026-12-23 20:08 |
| modified | `parser_integration.py` | 30590 | dc55393cdc3c0512a16e6b4926011e2c1a79063b888a06ab2cad4bf0329316e7 | 2026-12-23 20:08 |
| modified | `import_rules.py` | 10674 | 70b986378d0ad84494abf345d739d802880e234d5dffc57a03a12497c71bed89 | 2026-12-23 20:08 |
| modified | `row_source.py` | 8329 | d94aff06f1be1128ec67df7eda06c9f29663395dd729955c15bc08683af1eff3 | 2026-12-23 20:08 |
| modified | `worksheet.py` | 41126 | e8c99162b8a902d4489943c0c7ddd2008a2cfb9f2de0f4326cfdc74b090b019f | 2026-12-23 20:10 |
| modified | `import_worksheet_dialog.py` | 42888 | 972ab0bdf272ae72d0327edbe81c79e424926fe964fc062ac37e13548a466a7e | 2026-12-23 20:12 |
| modified | `config.py` | 13206 | 207bceff017b2fa27de7437f6ea14639445fbe0f38479e9c27a0694487f71656 | 2026-12-23 20:06 |
| modified | `pdf_import.py` | 11234 | 0002d0e66d4b80822a3722319020c2a85e4126c3b23d61974d863f2d82f17f9a | 2026-12-23 21:27 |
| modified | `packaging/cognifinance.spec` | 9617 | 40d70bdcdfe6d8b2713e1a5dd286aef41bf00141aefbe18fe021e3d8d5ae6f70 | 2026-12-23 20:08 |
| modified | `packaging/tools/verify_dist.py` | 13187 | 1d79263ba42786aae2dfb291cbb8e372d6af5ac496043ea6b1aecd7d4eb3d171 | 2026-12-23 20:07 |
| modified | `Changelog.md` | 100230 | 4d0a58bfae3a204cd0351974719dc9d5c863dda97e875d70f2989dd9a8402732 | 2026-12-23 21:27 |
| modified | `test/test_parser_integration.py` | 35774 | 9aed627e90fe9f36fa6f9e1849146f1ab5232a0ac87f9e4dd7faedf038bc921c | 2026-12-23 20:08 |
| modified | `test/test_worksheet.py` | 86101 | b16d2791da151d44fb31177b710e35c1d944bbad9c319fa90873182001b88092 | 2026-12-23 20:10 |
| modified | `test/test_import_worksheet_dialog.py` | 105882 | 1fa9fe9b5cc7f488a7261aaf8388c91f7121e6473c3785fbb2dd258d0c11fa9f | 2026-12-23 20:12 |

New (18): statement_corpus.py, statement_eval.py, statement_templates.py, positional_extract.py, docs/statement_corpus.md, the seven statement_template_data/shipped/*.json files, test/test_statement_corpus.py, test/test_statement_eval.py, test/test_positional_extract.py, test/test_auto_row_source.py, test/test_statement_templates.py, test/test_import_rules_base_currency.py.
Modified (13): parser_integration.py, import_rules.py, row_source.py, worksheet.py, import_worksheet_dialog.py, config.py, pdf_import.py, packaging/cognifinance.spec, packaging/tools/verify_dist.py, Changelog.md, test/test_parser_integration.py, test/test_worksheet.py, test/test_import_worksheet_dialog.py.
