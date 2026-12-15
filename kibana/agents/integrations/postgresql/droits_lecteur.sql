with relations as (
  select c.oid, c.relkind, n.nspname || '.' || c.relname as objet
  from pg_class c
  join pg_namespace n on n.oid = c.relnamespace
  where n.nspname not like 'pg\_%' and n.nspname <> 'information_schema'
    and c.relkind in ('r', 'v', 'm', 'p', 'f', 'S')
    and not exists (select 1 from pg_depend d where d.classid = 'pg_class'::regclass and d.objid = c.oid and d.deptype = 'e')
),
fonctions as (
  select p.oid, p.prokind, n.nspname, n.nspname || '.' || p.proname || '(' || oidvectortypes(p.proargtypes) || ')' as objet
  from pg_proc p
  join pg_namespace n on n.oid = p.pronamespace
  where n.nspname not like 'pg\_%' and n.nspname <> 'information_schema'
    and not exists (select 1 from pg_depend d where d.classid = 'pg_proc'::regclass and d.objid = p.oid and d.deptype = 'e')
)
select 'table' as type, r.objet, string_agg(privilege, ',' order by privilege) as detail
from relations r
cross join unnest(array['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) as privilege
where r.relkind <> 'S'
  and case when privilege in ('SELECT', 'INSERT', 'UPDATE', 'REFERENCES')
           then has_any_column_privilege(current_user, r.oid, privilege)
           else has_table_privilege(current_user, r.oid, privilege) end
group by r.objet
union all
select 'sequence', r.objet, string_agg(privilege, ',' order by privilege)
from relations r
cross join unnest(array['USAGE', 'SELECT', 'UPDATE']) as privilege
where r.relkind = 'S' and has_sequence_privilege(current_user, r.oid, privilege)
group by r.objet
union all
select 'fonction', f.objet, ''
from fonctions f
where has_function_privilege(current_user, f.oid, 'EXECUTE')
union all
select 'empreinte', f.objet, md5(pg_get_functiondef(f.oid))
from fonctions f
where f.nspname = 'supervision' and f.prokind <> 'a'
union all
select 'role', r.rolname::text, case when pg_has_role(current_user, r.oid, 'USAGE') then 'USAGE' else 'MEMBER' end
from pg_roles r
where r.rolname <> current_user and pg_has_role(current_user, r.oid, 'MEMBER')
union all
select 'attribut', a.attribut, ''
from pg_roles r
cross join lateral (values ('superuser', r.rolsuper), ('createrole', r.rolcreaterole), ('createdb', r.rolcreatedb),
                           ('bypassrls', r.rolbypassrls), ('replication', r.rolreplication)) as a (attribut, actif)
where r.rolname = current_user and a.actif
union all
select 'schema', n.nspname::text, 'CREATE'
from pg_namespace n
where n.nspname not like 'pg\_%' and n.nspname <> 'information_schema'
  and not exists (select 1 from pg_depend d where d.classid = 'pg_namespace'::regclass and d.objid = n.oid and d.deptype = 'e')
  and has_schema_privilege(current_user, n.oid, 'CREATE')
union all
select 'base', current_database()::text, 'CREATE'
where has_database_privilege(current_user, current_database(), 'CREATE')
union all
select 'releve', current_user::text, ''
order by type, objet;
