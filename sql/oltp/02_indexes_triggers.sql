CREATE INDEX ON accounts (customer_id);
CREATE INDEX ON cards (account_id);
CREATE INDEX ON loans (customer_id);
CREATE INDEX ON transactions (account_id, transaction_at);
CREATE INDEX ON transactions (transaction_at);
CREATE INDEX ON transactions (transaction_id) WHERE status = 'pending';

CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END $$;

-- Hər köçürülən cədvəl üçün: updated_at trigger-i və incremental oxuma indeksi
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['currencies','exchange_rates','branches','customers','accounts','cards',
                             'merchants','transaction_types','transactions','loans','loan_payments']
    LOOP
        EXECUTE format('CREATE TRIGGER trg_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at()', t);
        EXECUTE format('CREATE INDEX ON %I (updated_at)', t);
    END LOOP;
END $$;
