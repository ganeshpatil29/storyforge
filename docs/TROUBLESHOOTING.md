# StoryForge AI environment troubleshooting

## `python` is 3.11 or command is missing

Install Python 3.12 from python.org or use `winget install --id Python.Python.3.12`. Ensure Python 3.12 and its Scripts directory are on PATH. Open a new PowerShell window and check `python --version`, `py -0p`, and `python3.12 --version`. Keep Python 3.11 if another project uses it; invoke the 3.12 executable explicitly where needed.

## `py` reports “No installed Python found”

This usually indicates that the Python launcher cannot discover the existing install. Use `where.exe python`, check the app execution aliases in Windows Settings, and repair the launcher from the Python installer if needed. Do not remove other Python versions just to fix the launcher.

## `cl` is not recognized

The Build Tools IDE/installer can exist without the MSVC compiler workload. Open Visual Studio Installer, modify Build Tools 2022, select **Desktop development with C++**, and include MSVC x64/x86 tools plus a Windows SDK. `cl.exe` is normally only added to PATH by a Visual Studio Developer Command Prompt; the verification script instead searches the install tree.

## Rust target mismatch

Check `rustup show` and `rustup target list --installed`. Install the stable MSVC target with `rustup target add x86_64-pc-windows-msvc` if it is missing. Rust's MSVC linker still requires the Visual C++ Build Tools and Windows SDK.

## WebView2 check fails

Check Edge Update's WebView2 Evergreen Runtime entry in Apps > Installed apps or install/update the Evergreen Runtime from Microsoft's official WebView2 page. The machine-level runtime key used by the script is the documented 64-bit Windows location. Re-run verification in a fresh shell.

## PATH changes do not appear

Close and reopen PowerShell/terminal windows. Check `$env:Path` and `Get-Command <tool> -All`; resolve conflicting old installs before editing PATH. Avoid adding temporary tool directories permanently.

## FFmpeg command is missing

Verify the installation directory and add its `bin` directory to PATH through Windows Environment Variables, then open a new terminal. `ffmpeg -version` should print the build version.

## Verification script shows a missing requirement

Run `.\scripts\verify_environment.ps1 -Json` and inspect the relevant `Found`, `Path`, and `Version` values. The script is diagnostic only; it does not install software or modify PATH.

## GPU or hardware information is unknown

Run `.\scripts\hardware_check.ps1 -Json`. The report distinguishes values returned by Windows from values that Windows cannot reliably expose. Do not treat `AdapterRAM` as confirmed VRAM or assume AMD ROCm support without checking the exact GPU and supported software stack.
