-- SCD2-nin təsiri: dövriyyəni müştərinin TRANZAKSİYA ANINDAKI seqmenti və İNDİKİ seqmenti üzrə müqayisə.
-- Fərq, seqmenti dəyişmiş müştərilərdən gəlir. SCD1 olsaydı, keçmiş hesabatlar da indiki seqmentlə dəyişərdi.
WITH current_segment AS (SELECT customer_id, segment FROM dwh.dim_customer FINAL WHERE is_current = 1)
SELECT seqment,
       sumIf(azn, nov = 'o vaxtkı') AS o_vaxtki_seqmentle,
       sumIf(azn, nov = 'indiki') AS indiki_seqmentle,
       indiki_seqmentle - o_vaxtki_seqmentle AS ferq
FROM (
    SELECT 'o vaxtkı' AS nov, toString(customer_segment) AS seqment, amount_azn AS azn FROM dwh.v_transactions WHERE status = 'completed'
    UNION ALL
    SELECT 'indiki', toString(c.segment), t.amount_azn
    FROM dwh.v_transactions AS t JOIN current_segment AS c ON t.customer_id = c.customer_id WHERE t.status = 'completed'
)
GROUP BY seqment
ORDER BY seqment;
