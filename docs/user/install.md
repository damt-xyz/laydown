# Install and uninstall

Laydown runs on 64-bit Windows 10 or 11, macOS 11 or later (Apple silicon and Intel) and 64-bit Linux desktops (X11
or Wayland). The downloads include everything they need; Python is only required if you run from source.

## Microsoft Store (Windows)

Get Laydown from the [Microsoft Store](https://apps.microsoft.com/detail/9NK737K3435N). The Store version is signed
and updates itself, and buying it supports development. It is a one-time purchase after a 15-day free trial, with no
subscription and no ads. Every feature works during the trial.

## Downloads from GitHub

Every [release](https://github.com/damt-xyz/laydown/releases/latest) has free builds of the same open-source app.
They are not code-signed yet (signing costs money), so you will see a "publisher unknown" warning the first time.

### Windows: portable zip

Download `Laydown-<version>-windows-x64-portable.zip`, unzip it anywhere and run `Laydown.exe`. SmartScreen warns
once: choose **More info → Run anyway**.

### Windows: .msix installer

The `.msix` is signed with the project's own certificate, so Windows has to trust that certificate once first.
Download `Laydown-msix-signing.cer` from the same release, then in an elevated (administrator) PowerShell:

```powershell
Import-Certificate -FilePath .\Laydown-msix-signing.cer -CertStoreLocation Cert:\LocalMachine\TrustedPeople
Add-AppxPackage .\Laydown-<version>-windows-x64.msix
```

Skipping the trust step gives error `0x800B010A`. You only do it once: releases share the same certificate.

### macOS

Download `Laydown-<version>-macos-arm64.dmg` (Apple silicon) or `Laydown-<version>-macos-x86_64.dmg` (Intel) and drag
Laydown to Applications. The app is not code-signed yet, so open it the first time with right-click → **Open**.

### Linux

Download `Laydown-<version>-linux-x86_64.tar.gz`, extract it and run `./laydown`. No Python or Qt needed.

### From source

See [Build from source](../development/build-from-source.md). It works on any platform with Python 3.10 or later.

## 32-bit Windows

There is no 32-bit build. PyQt6, the toolkit the interface is built on, only publishes 64-bit Windows packages, and
building it for 32-bit would mean compiling Qt itself from source.

## Updates

The Microsoft Store version updates itself. For the GitHub builds, download the new release and replace the old
copy. What changed is in the [changelog](../../CHANGELOG.md).

## Uninstall

- **Microsoft Store or .msix:** uninstall Laydown from Windows Settings → Apps.
- **Portable zip, Linux:** delete the folder.
- **macOS:** drag Laydown from Applications to the Trash.

Laydown remembers its window settings with Qt's standard settings store (on Windows, the registry key
`HKEY_CURRENT_USER\Software\Laydown\Laydown`). Presets saved from the Presets menu, and the sample booklet, are in
`%LOCALAPPDATA%\Laydown` on Windows, `~/Library/Application Support/Laydown` on macOS and `~/.local/share/Laydown` on
Linux.
