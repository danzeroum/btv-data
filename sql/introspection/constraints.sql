SELECT n.nspname::text AS schema_name,
       c.relname::text AS table_name,
       con.conname::text AS constraint_name,
       con.contype::text AS kind,
       array_agg(a.attname::text ORDER BY k.ord) AS column_names
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.attnum
WHERE con.contype IN ('p', 'u')
  AND n.nspname = ANY(%(schemas)s)
GROUP BY n.nspname, c.relname, con.conname, con.contype
ORDER BY n.nspname, c.relname, con.conname
