{# 日本の Wikidata の項目の画像（P18）の情報。pipelines/commons.py が Commons の API から取り、data/files/file.ndjson.gz に書く #}

select *
from read_json(
    'data/files/file.ndjson.gz',
    format = 'newline_delimited',
    columns = {
        'file_name': 'VARCHAR',
        'mime': 'VARCHAR',
        'width': 'INTEGER',
        'height': 'INTEGER',
        'size_bytes': 'BIGINT',
        'image_url': 'VARCHAR',
        'thumbnail_url': 'VARCHAR',
        'thumbnail_width': 'INTEGER',
        'thumbnail_height': 'INTEGER',
        'artist': 'VARCHAR',
        'artist_html': 'VARCHAR',
        'credit': 'VARCHAR',
        'license': 'VARCHAR',
        'license_url': 'VARCHAR',
        'usage_terms': 'VARCHAR',
        'attribution_required': 'BOOLEAN',
        'copyrighted': 'BOOLEAN',
        'restrictions': 'VARCHAR[]',
        'source_url': 'VARCHAR'
    }
)
