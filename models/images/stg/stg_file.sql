{# raw の列名を公開名にそろえる。mime は media_type、真偽の列は is_ を付ける #}

select
    file_name,
    mime as media_type,
    width,
    height,
    size_bytes,
    image_url,
    thumbnail_url,
    thumbnail_width,
    thumbnail_height,
    artist,
    artist_html,
    credit,
    license,
    license_url,
    usage_terms,
    attribution_required as is_attribution_required,
    copyrighted as is_copyrighted,
    restrictions,
    source_url
from {{ ref('raw_file') }}
