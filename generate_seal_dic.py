#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""由 seal_map.json 生成 zh_SEAL.dic / zh_SEAL.aff。

用法：
    python3 generate_seal_dic.py
    python3 generate_seal_dic.py --preferred-only   # 每个现代字只取首选篆形

只做字符级；词级 delta 留给后续（见 seal_lib 的 TODO）。
"""
import argparse
import json

import seal_lib


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map", nargs="?", default=seal_lib.DEFAULT_MAP,
                        help="seal_map.json（默认本仓库）")
    parser.add_argument("--out-dir", default=seal_lib.HERE)
    parser.add_argument("--name", default="zh_SEAL")
    parser.add_argument("--preferred-only", action="store_true",
                        help="现代字 -> 篆只写首选篆形（默认写出全部）")
    parser.add_argument("--compat", choices=("off", "input", "both"), default="off",
                        help="兼容表意文字：off=不处理（默认）；input=加 兼容形->篆；both=再加 篆->兼容形")
    args = parser.parse_args()

    with open(args.map, encoding="utf-8") as f:
        seal_map = json.load(f)

    stats = seal_lib.emit_dic(
        seal_map,
        out_dir=args.out_dir,
        name=args.name,
        preferred_only=args.preferred_only,
        compat_mode=args.compat,
    )
    print(f"head:       {stats['heads']}")
    print(f"条目:       {stats['entries']}")
    print(f"多目标 head: {stats['multi_heads']}")
    print(f"兼容形模式: {stats['compat_mode']}")
    print(f"written: {stats['dic']}")
    print(f"written: {stats['aff']}")


if __name__ == "__main__":
    main()
