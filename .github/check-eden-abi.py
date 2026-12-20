"""Check the test NRO against the Eden plugin ABI captured for this build."""

import argparse
import hashlib
import json
import re
import struct
from pathlib import Path

PROVIDERS = {
    "libssbu_pia_manager.nro": r"ssbu_pia_manager_",
    "libssbusync.nro": r"ssbusync_",
    "libsmashline_plugin.nro": r"smashline_",
    "libimgui_smash.nro": r"(?:imgui_|ig[A-Z])",
    "libnro_hook.nro": r"add_nro_(?:load|unload)_hook",
}
ABI_VERSIONS = {
    "ssbu-pia-interface": (r"API_VERSION", 3),
    "ssbusync-guest": (r"SSBUSYNC_API_VERSION", 3),
}


def nro_symbols(blob):
    module_offset, = struct.unpack_from("<I", blob, 4)
    if blob[0x10:0x14] != b"NRO0" or blob[module_offset:module_offset + 4] != b"MOD0":
        raise ValueError("Expected an NRO with a MOD0 header")

    dynamic_offset, = struct.unpack_from("<i", blob, module_offset + 4)
    tags = {}
    dynamic_start = module_offset + dynamic_offset
    for offset in range(dynamic_start, len(blob) - 15, 16):
        tag, value = struct.unpack_from("<QQ", blob, offset)
        if tag == 0:
            break
        tags[tag] = value

    symbol_table, string_table, hash_table = tags[6], tags[5], tags[4]
    count, = struct.unpack_from("<I", blob, hash_table + 4)
    if symbol_table + 24 * count > len(blob):
        raise ValueError("Invalid NRO symbol table")

    imports, exports = set(), set()
    for index in range(1, count):
        name_offset, info, visibility, section, _, _ = struct.unpack_from(
            "<IBBHQQ", blob, symbol_table + 24 * index
        )
        start = string_table + name_offset
        end = blob.index(b"\0", start)
        name = blob[start:end].decode("ascii")
        if not name:
            continue
        if section == 0:
            imports.add(name)
        elif info >> 4 in (1, 2) and visibility & 3 in (0, 3):
            exports.add(name)

    return imports, exports


def capture(plugin_directory):
    providers = {}
    for filename, pattern in PROVIDERS.items():
        blob = (plugin_directory / filename).read_bytes()
        _, exports = nro_symbols(blob)
        names = sorted(symbol for symbol in exports if re.match(pattern, symbol))
        providers[filename] = {
            "sha256": hashlib.sha256(blob).hexdigest(),
            "exports": names,
        }
    print(json.dumps(providers, indent=2))


def check_versions(metadata_path):
    packages = json.loads(metadata_path.read_text(encoding="utf-8"))["packages"]
    for package_name, (constant, version) in ABI_VERSIONS.items():
        package = next(p for p in packages if p["name"] == package_name)
        source_path = Path(package["manifest_path"]).parent / "src/lib.rs"
        source = source_path.read_text(encoding="utf-8")
        if not re.search(rf"(?m)^(?:pub )?const {constant}: u32 = {version};$", source):
            raise SystemExit(f"{package_name} does not use the required ABI {version}")
        print(f"{package_name}: ABI {version}")


def check_artifact(artifact_path, contract_path):
    blob = artifact_path.read_bytes()
    imports, _ = nro_symbols(blob)
    contract = json.loads(contract_path.read_text(encoding="utf-8-sig"))
    missing = []
    for filename, pattern in PROVIDERS.items():
        expected = {name for name in imports if re.match(pattern, name)}
        # SsbuSync and Smashline also look up exported names by string at runtime.
        if filename in ("libssbusync.nro", "libsmashline_plugin.nro"):
            expected.update(
                match.decode("ascii")
                for match in re.findall(rb"(?:" + pattern.encode("ascii")
                                        + rb")[a-z0-9_]+(?=\x00)", blob)
            )
        if not expected:
            raise SystemExit(f"No checked imports found for {filename}")
        unavailable = expected.difference(contract[filename]["exports"])
        missing.extend(f"{filename}: {symbol}" for symbol in sorted(unavailable))
        print(f"{filename}: checked {len(expected)}, missing {len(unavailable)}")

    if missing:
        raise SystemExit("\n".join(missing))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--capture", type=Path)
    group.add_argument("--metadata", type=Path)
    group.add_argument("--artifact", type=Path)
    parser.add_argument(
        "--contract", type=Path, default=Path(__file__).with_name("eden-test-abi.json")
    )
    args = parser.parse_args()
    if args.capture:
        capture(args.capture)
    elif args.metadata:
        check_versions(args.metadata)
    else:
        check_artifact(args.artifact, args.contract)


if __name__ == "__main__":
    main()
