"""Export minimal Unity TypeTree schemas required by the Android BYOG C# patcher."""

import argparse
import os
import struct
from UnityPy.helpers.Tpk import get_common_strings, get_typetree_node
from UnityPy.helpers.UnityVersion import UnityVersion

CLASS_IDS = (
    141,  # BuildSettings
    129,  # PlayerSettings
    30,   # GraphicsSettings
    28,   # Texture2D
    49,   # TextAsset
)

SAMPLE_VERSIONS = [f"2020.3.{p}f1" for p in range(0, 49)]


def write_str(buf: bytearray, s: str) -> None:
    b = s.encode("utf-8")
    buf.extend(struct.pack("<H", len(b)))
    buf.extend(b)


def main():
    parser = argparse.ArgumentParser(description="Export minimal Unity 2020.3 TypeTree schema pack.")
    parser.add_argument(
        "--out",
        default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "launcher_src", "assets", "byog_schema.bin"),
        help="Output schema binary path",
    )
    args = parser.parse_args()

    common = get_common_strings()
    unique_schemas = {}  # signature -> (schema_id, dict_list)
    version_map = {}     # (ver_str, cid) -> schema_id

    for vstr in SAMPLE_VERSIONS:
        ver = UnityVersion.from_str(vstr)
        for cid in CLASS_IDS:
            node = get_typetree_node(cid, ver)
            lst = node.to_dict_list()
            key = (
                cid,
                tuple(
                    (
                        n.get("m_Version", 0),
                        n["m_Level"],
                        n.get("m_TypeFlags", 0),
                        n["m_Type"],
                        n["m_Name"],
                        n.get("m_ByteSize", 0),
                        n.get("m_Index", 0),
                        n.get("m_MetaFlag", 0),
                        n.get("m_RefTypeHash", 0),
                    )
                    for n in lst
                ),
            )
            if key not in unique_schemas:
                unique_schemas[key] = (len(unique_schemas), cid, lst)
            version_map[(vstr, cid)] = unique_schemas[key][0]

    out = bytearray(b"BYS1")
    out.extend(struct.pack("<H", len(common)))
    for off, s in sorted(common.items()):
        out.extend(struct.pack("<I", off))
        write_str(out, s)

    out.extend(struct.pack("<H", len(unique_schemas)))
    for _, (sid, cid, lst) in sorted(unique_schemas.items(), key=lambda kv: kv[1][0]):
        out.extend(struct.pack("<IiH", sid, cid, len(lst)))
        for n in lst:
            out.extend(struct.pack("<hBB", n.get("m_Version", 0), n["m_Level"], n.get("m_TypeFlags", 0)))
            write_str(out, n["m_Type"])
            write_str(out, n["m_Name"])
            out.extend(
                struct.pack(
                    "<iiiQ",
                    n.get("m_ByteSize", 0),
                    n.get("m_Index", 0),
                    n.get("m_MetaFlag", 0),
                    n.get("m_RefTypeHash", 0),
                )
            )

    out.extend(struct.pack("<I", len(version_map)))
    for (vstr, cid), sid in sorted(version_map.items()):
        write_str(out, vstr)
        out.extend(struct.pack("<iH", cid, sid))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "wb") as f:
        f.write(out)

    print(
        f"Exported {len(unique_schemas)} unique schemas across {len(SAMPLE_VERSIONS)} Unity 2020.3 versions "
        f"({len(out)} bytes) -> {args.out}"
    )


if __name__ == "__main__":
    main()
