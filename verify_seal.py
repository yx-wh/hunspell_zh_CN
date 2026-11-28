#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 libhunspell API（hunspell_probe）回归 zh_SEAL。

不能用 `hunspell -a/-m/-s`：≤1.7.3 的 CLI 不认区间内的汉字，非 BMP
的小篆更进不了分词器。见 README「验证」一节。

用法：
    python3 verify_seal.py
    python3 verify_seal.py --dic zh_SEAL.dic --aff zh_SEAL.aff
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PROBE = os.path.join(HERE, os.pardir, "mazegaki-dic", "tools", "hunspell_probe")

# (输入, 期望至少出现的一个 st:)
CASES = [
    ("一", "\U0003D000"),
    ("\U0003D000", "一"),
    ("年", "\U0003E421"),
    ("\U0003E421", "年"),
    ("國", "\U0003E1D3"),
    ("国", "\U0003E1D3"),
    ("\U0003E1D3", "國"),
    ("桜", "\U0003E182"),          # 日本新字体单向
    ("\U0003E182", "櫻"),          # 中文侧反向（不是 JP 侧）
]

# 只有 extended 桥才有的用例：存在才检查，不存在不算失败。
OPTIONAL_CASES = [
    ("參", "\U0003E379"),
    ("乘", "\U0003DFA7"),
    ("不", "\U0003F27C"),   # 兼容形 -> 不 的篆（--compat input/both）
    ("力", "\U0003F940"),   # 兼容形 -> 力 的篆
]


def run_probe(probe, aff, dic, words):
    proc = subprocess.run(
        [probe, aff, dic],
        input="\n".join(words) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    result = {}
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            result[parts[0]] = (parts[1], parts[2])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dic", default=os.path.join(HERE, "zh_SEAL.dic"))
    parser.add_argument("--aff", default=os.path.join(HERE, "zh_SEAL.aff"))
    parser.add_argument("--probe", default=DEFAULT_PROBE)
    args = parser.parse_args()

    if not os.path.exists(args.probe):
        print(f"跳过：找不到 hunspell_probe（{args.probe}）")
        return 0
    if not os.path.exists(args.dic) or not os.path.exists(args.aff):
        print("跳过：zh_SEAL.dic / .aff 尚未生成")
        return 0

    words = [word for word, _ in CASES + OPTIONAL_CASES]
    result = run_probe(args.probe, args.aff, args.dic, words)

    failures = []
    for word, expected in CASES:
        spell, stems = result.get(word, ("0", ""))
        if spell != "1" or expected not in stems.split(";"):
            failures.append((word, expected, spell, stems))

    checked_optional = 0
    for word, expected in OPTIONAL_CASES:
        spell, stems = result.get(word, ("0", ""))
        if spell != "1":
            continue  # safe 模式下的已知缺口：词典里没有这个词
        checked_optional += 1
        if expected not in stems.split(";"):
            failures.append((word, expected, spell, stems))

    if failures:
        print("失败:")
        for word, expected, spell, stems in failures:
            print(f"  {word!r}: 期望 {expected!r}, 得到 spell={spell} st={stems!r}")
        return 1

    suffix = f" + {checked_optional} 个可选用例" if checked_optional else ""
    print(f"通过：{len(CASES)} 个固定用例{suffix}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
