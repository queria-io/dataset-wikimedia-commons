-- 日本の項目の画像は約 9.3 万枚（2026-12）。取得が途中で止まって大きく減っていないこと
select count(*) as files
from {{ ref('files') }}
having count(*) < 50000
