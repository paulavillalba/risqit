select json_build_object(
 'tables', (select json_agg(json_build_object('name', c.relname,
    'columns', (select json_agg(json_build_object('name',a.attname,'type',format_type(a.atttypid,a.atttypmod),'notnull',a.attnotnull,'identity',a.attidentity) order by a.attnum)
                from pg_attribute a where a.attrelid=c.oid and a.attnum>0 and not a.attisdropped)) order by c.relname)
   from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'),
 'constraints', (select json_agg(json_build_object('table',cl.relname,'name',co.conname,'type',co.contype,
    'cols',(select json_agg(a.attname order by k.ord) from unnest(co.conkey) with ordinality k(n,ord) join pg_attribute a on a.attrelid=co.conrelid and a.attnum=k.n),
    'reftable',rf.relname,
    'refcols',(select json_agg(a.attname order by k.ord) from unnest(co.confkey) with ordinality k(n,ord) join pg_attribute a on a.attrelid=co.confrelid and a.attnum=k.n),
    'ondelete',co.confdeltype) order by cl.relname, co.conname)
   from pg_constraint co join pg_class cl on cl.oid=co.conrelid left join pg_class rf on rf.oid=co.confrelid
   join pg_namespace n on n.oid=cl.relnamespace where n.nspname='public' and co.contype in ('p','f','u')),
 'uniqueidx', (select json_agg(json_build_object('table',t.relname,'name',i.relname,'def',pg_get_indexdef(i.oid)))
   from pg_index x join pg_class i on i.oid=x.indexrelid join pg_class t on t.oid=x.indrelid join pg_namespace n on n.oid=t.relnamespace
   where n.nspname='public' and x.indisunique and not x.indisprimary and not exists(select 1 from pg_constraint co where co.conindid=i.oid)),
 'enums', (select json_agg(json_build_object('name',t.typname,'values',(select json_agg(e.enumlabel order by e.enumsortorder) from pg_enum e where e.enumtypid=t.oid)) order by t.typname)
   from pg_type t join pg_namespace n on n.oid=t.typnamespace where n.nspname='public' and t.typtype='e')
);
