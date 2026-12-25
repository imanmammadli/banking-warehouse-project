"""OLTP datasının məntiqi uyğunluğunu yoxlayır. Hər sorğu pozuntu sayını qaytarır."""
from .db import connect

CHECKS = {
    "balans = ilkin balans + tamamlanmış tranzaksiyalar": """
        SELECT count(*) FROM accounts a LEFT JOIN (
            SELECT account_id, sum(CASE WHEN tt.direction = 'C' THEN amount ELSE -(amount + fee) END) AS s
            FROM transactions t JOIN transaction_types tt USING (transaction_type_id)
            WHERE status = 'completed' GROUP BY 1
        ) t USING (account_id) WHERE a.balance <> a.opening_balance + coalesce(t.s, 0)""",
    "seed datasında balans heç vaxt mənfi olmayıb": """
        SELECT count(*) FROM (
            SELECT a.opening_balance + sum(CASE WHEN tt.direction = 'C' THEN amount ELSE -(amount + fee) END)
                   OVER (PARTITION BY account_id ORDER BY transaction_id) AS b
            FROM transactions t JOIN transaction_types tt USING (transaction_type_id) JOIN accounts a USING (account_id)
            WHERE t.status = 'completed' AND t.updated_at = t.created_at
              AND t.created_at = (SELECT created_at FROM generation_log WHERE kind = 'seed')) x
        WHERE b < 0""",
    "köçürmə cütləri tam və bərabərdir": """
        SELECT count(*) FROM (
            SELECT reference_no FROM transactions WHERE transaction_type_id IN (3, 4) GROUP BY 1
            HAVING count(*) <> 2 OR min(amount) <> max(amount) OR min(status) <> max(status)
                OR min(currency_code) <> max(currency_code) OR min(account_id) = max(account_id)) x""",
    "hesab açılmamışdan əvvəl tranzaksiya yoxdur":
        "SELECT count(*) FROM transactions t JOIN accounts a USING (account_id) WHERE t.transaction_at < a.opened_at",
    "gələcək tarixli tranzaksiya yoxdur":
        "SELECT count(*) FROM transactions WHERE transaction_at > now()",
    "tranzaksiya valyutası hesabın valyutasıdır":
        "SELECT count(*) FROM transactions t JOIN accounts a USING (account_id) WHERE t.currency_code <> a.currency_code",
    "kart tranzaksiyanın hesabına aiddir":
        "SELECT count(*) FROM transactions t JOIN cards c USING (card_id) WHERE t.account_id <> c.account_id",
}


def check():
    failed = 0
    with connect() as conn:
        for name, sql in CHECKS.items():
            bad = conn.execute(sql).fetchone()[0]
            failed += bad > 0
            print(f"{'XƏTA' if bad else 'OK  '} {name}" + (f": {bad} sətir" if bad else ""))
        print("Tranzaksiya sayı:", conn.execute("SELECT count(*) FROM transactions").fetchone()[0])
    if failed:
        raise SystemExit(1)
