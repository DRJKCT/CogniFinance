# Windows packaging

The Windows build runs from GitHub Actions on pushes to `main`, pull requests
to `main`, and version tags. It builds the PyInstaller bundle, runs the
offscreen launch smoke test, compiles the per-user Inno Setup installer, and
uploads both the installer and portable ZIP as the `CogniFinance-Windows`
workflow artifact. The artifacts include SHA-256 checksums and are available
for 30 days; download them from the run's **Summary** page. Pushing a tag
matching `v<APP_VERSION>` also publishes those files as GitHub release assets.
The Windows bundle includes a console test-runner sidecar with pytest and the
integrity tests used by the app's scheduled audits.

To build locally on Windows, install Python 3.14, Rust, and Inno Setup, then
install the packages in `requirements.txt` and PyInstaller 6.22.3. Build and
install the Rust extension before packaging:

```powershell
maturin build --release --manifest-path rust_crypto/Cargo.toml --interpreter python --out dist/wheels
python -m pip install --no-index --find-links dist/wheels cogni_vault
python packaging/tools/collect_licenses.py --output packaging/LICENSES
pwsh -File packaging/build_windows.ps1 -PythonExe (Get-Command python).Source
$version = (Select-String -Path config.py -Pattern '^APP_VERSION\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"').Matches[0].Groups[1].Value
iscc "/DCOGNI_VERSION=$version" packaging/installer.iss
```

The result is `dist/CogniFinance-<version>-win64-setup.exe`; the portable
bundle and its checksum are also written to `dist/`. The installer is unsigned,
so Windows SmartScreen may warn when it is first downloaded. User data is kept
outside the installation directory and is not removed by uninstalling.
