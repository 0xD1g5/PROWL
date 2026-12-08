#!/usr/bin/env python3
"""Bundled offline OUI lookup (Wireshark 'manuf' format).
Handles 24/28/36-bit IEEE prefixes (MA-L/MA-M/MA-S). Locally administered
(randomized) MACs are never looked up; they are labeled as such.
"""
import os, re

class OUI:
    def __init__(self, path):
        # buckets keyed by prefix length in bits -> {int_prefix: short_name}
        self.by_bits={24:{},28:{},36:{}}
        for line in open(path,encoding='utf-8',errors='replace'):
            line=line.rstrip('\n')
            if not line or line.startswith('#'): continue
            parts=line.split('\t')
            if len(parts)<2: continue
            mac=parts[0].strip(); short=parts[1].strip()
            long_=parts[2].strip() if len(parts)>2 else short
            bits=24
            if '/' in mac:
                mac,bits=mac.split('/'); bits=int(bits)
            hexs=mac.replace(':','').replace('-','').upper()
            need=bits//4
            hexs=hexs[:need]
            try: val=int(hexs,16)
            except: continue
            self.by_bits.setdefault(bits,{})[val]=long_ or short

    @staticmethod
    def _prefix_int(mac_hex, bits):
        return int(mac_hex[:bits//4],16)

    def lookup(self, mac):
        h=mac.replace(':','').replace('-','').upper()
        if len(h)<6: return None
        # locally administered bit (second-least-significant of first octet)
        first=int(h[:2],16)
        if first & 0b10:
            return 'Locally administered (randomized)'
        # try most specific first: 36, then 28, then 24
        for bits in (36,28,24):
            need=bits//4
            if len(h)<need: continue
            val=int(h[:need],16)
            hit=self.by_bits.get(bits,{}).get(val)
            if hit: return hit
        return None

if __name__=='__main__':
    import sys
    o=OUI(os.path.join(os.path.dirname(__file__),'data','manuf'))
    for m in sys.argv[1:]:
        print(m, '->', o.lookup(m))
