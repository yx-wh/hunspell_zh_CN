#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 OpenCC 小篆表 + 可选手工桥 + 日本新字体表，生成 seal_map.json。

用法：
    # 安全模式：只用 OpenCC 现有的 SealVariants（推荐先跑这个）
    python3 build_seal_data.py

    # 叠加手工桥
    python3 build_seal_data.py --bridge-mode extended

    # 指定 OpenCC 词典目录
    python3 build_seal_data.py --opencc-data /path/to/OpenCC/data/dictionary

设计：桥是数据，不是代码。OpenCC 后续补全 SealVariants 后，直接重跑；
手工桥可以整份删掉，生成链不变。
"""
import argparse
import json
import os

import seal_lib


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--opencc-data", default=seal_lib.DEFAULT_OPENCC_DATA,
                        help="OpenCC data/dictionary 目录（默认 ../OpenCC/data/dictionary）")
    parser.add_argument("--bridge", default=seal_lib.DEFAULT_BRIDGE,
                        help="手工桥 JSON（默认 seal_bridge.json）")
    parser.add_argument("--bridge-mode", choices=("safe", "extended"), default="safe",
                        help="safe=只用 OpenCC；extended=再叠手工桥")
    parser.add_argument("--jp", default=seal_lib.DEFAULT_JP,
                        help="jp_shinjitai.json（默认本仓库）")
    parser.add_argument("--no-jp", action="store_true", help="不生成日本新字体段")
    parser.add_argument("--out", default=seal_lib.DEFAULT_MAP,
                        help="输出 seal_map.json")
    args = parser.parse_args()

    seal_map = seal_lib.build_map(
        opencc_data=args.opencc_data,
        bridge_path=args.bridge,
        bridge_mode=args.bridge_mode,
        jp_path=None if args.no_jp else args.jp,
    )

    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(seal_map, f, ensure_ascii=False, indent=2)
        f.write("\n")

    meta = seal_map["meta"]
    print(f"篆字:       {meta['seal_chars']}")
    print(f"不同隸定:   {meta['distinct_mckj']}")
    print(f"现代字:     {meta['modern_chars']}")
    print(f"日本新字体: {meta['jp_chars']}")
    print(f"桥模式:     {meta['bridge_mode']}")
    if seal_map["warnings"]:
        print("警告:")
        for warning in seal_map["warnings"]:
            print("  - " + warning)
    print(f"written: {args.out}")


if __name__ == "__main__":
    main()
