-- Növ üzrə uğursuz və gözləyən əməliyyatların payı
SELECT transaction_type_name AS nov, count() AS cemi,
       countIf(status = 'failed') AS ugursuz, countIf(status = 'pending') AS gozleyen,
       round(100 * ugursuz / cemi, 2) AS ugursuz_faiz
FROM dwh.v_transactions
GROUP BY nov
ORDER BY ugursuz_faiz DESC;
