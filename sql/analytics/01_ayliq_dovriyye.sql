-- Aylıq dövriyyə və əvvəlki aya nisbətən artım (%). İlk və cari ay natamam ola bilər.
SELECT toStartOfMonth(transaction_at) AS ay,
       count() AS tranzaksiya_sayi,
       sum(amount_azn) AS dovriyye_azn,
       round((toFloat64(dovriyye_azn) / nullIf(toFloat64(lagInFrame(sum(amount_azn)) OVER (ORDER BY toStartOfMonth(transaction_at)
             ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)), 0) - 1) * 100, 1) AS artim_faiz
FROM dwh.v_transactions
WHERE status = 'completed'
GROUP BY ay
ORDER BY ay;
