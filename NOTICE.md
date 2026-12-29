# Downfyn distribution notices

Downfyn's original application, tests and tooling are MIT licensed. See [LICENSE](LICENSE). The proof runs a separately built aria2c over its documented JSON-RPC interface. Its source, the change in engine/redirect.patch and its executable are outside the application MIT grant.

- Blood 0.0.25 is MIT licensed. Retain its license, third-party notices and Unicode license.
- aria2 1.37.0 includes GPL-2.0-or-later source. The Downfyn patch to Request.cc rejects external, non-HTTP(S), credential-bearing and downgrade redirects before connection. The 2026-12-29 changes to HttpRequestCommand.cc, HttpResponseCommand.cc and RpcMethodImpl.cc restrict request headers, disable cookie storage and report the applied policy. Additions retain the corresponding upstream file terms. For the linked helper build use GPLv3 under the later-version option. Include GPLv3, upstream COPYING, AUTHORS, LICENSE.OpenSSL and the corresponding helper source archive.
- OpenSSL 3.5.10 uses Apache-2.0. Retain its license. Do not assume an exception referring to the legacy OpenSSL license covers this version.
- Linux includes wgpu-native v29.0.1.1 under its MIT option. Audit transitive native notices before public release.

The proof archives include a licenses directory. Keep each binary with its matching downfyn-helper-source archive and checksum list. To rebuild the helper, unpack that archive in an empty directory, check the hashes in build-inputs.json, install Python 3.13+, a C/C++ toolchain, Perl, pkg-config, patch, tar and make, then run `bash engine/build.sh`. On Windows use an MSYS2 UCRT64 shell with the UCRT64 Python package.

After a successful build, read the directory name from `.local/build/engine-dir`. Copy `.local/build/<directory-name>/aria2-1.37.0/src/aria2c` (`aria2c.exe` on Windows) alongside `proof.py`. Update the helper's SHA-256 entry in `checksums.json` when replacing the binary.

These are development proofs for controlled local fixtures. Run `python3 proof.py window` from the extracted directory with Python 3.13+. The test harness starts both the native window and its isolated transfer engine. Closing the window ends the proof and discards its temporary files.
