-- Günün saatları üzrə kanal aktivliyi (Bakı vaxtı ilə)
SELECT toHour(transaction_at) AS saat,
       countIf(channel = 'pos') AS pos, countIf(channel = 'mobile') AS mobil,
       countIf(channel = 'atm') AS bankomat, countIf(channel = 'branch') AS filial
FROM dwh.v_transactions
GROUP BY saat
ORDER BY saat;
