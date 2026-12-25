import argparse

from .check import check
from .seed import seed
from .simulate import simulate

p = argparse.ArgumentParser(prog="generator", description="Bank OLTP bazası üçün sintetik data")
sub = p.add_subparsers(dest="cmd", required=True)
s = sub.add_parser("seed", help="boş bazanı doldur")
s.add_argument("--transactions", type=int, required=True, help="tranzaksiya sətirlərinin dəqiq sayı")
s.add_argument("--customers", type=int, help="default: transactions / 100")
s.add_argument("--accounts", type=int, help="default: customers * 2")
s.add_argument("--loans", type=int, help="default: customers * 0.15")
s.add_argument("--reset", action="store_true", help="MÖVCUD DATANI SİLİB yenidən doldur")
s.add_argument("--seed", type=int, default=42, dest="rng_seed", help="eyni seed eyni təsadüfi ardıcıllığı verir")
m = sub.add_parser("simulate", help="mövcud bazaya yeni fəaliyyət əlavə et")
m.add_argument("--transactions", type=int, required=True)
m.add_argument("--seed", type=int, dest="rng_seed")
sub.add_parser("check", help="datanın uyğunluğunu yoxla")

args = vars(p.parse_args())
{"seed": seed, "simulate": simulate, "check": check}[args.pop("cmd")](**args)
