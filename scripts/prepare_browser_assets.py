"""Download only public browser libraries to an external cache before offline UI tests."""
import hashlib
from pathlib import Path
import tempfile
from urllib.request import urlopen

ASSETS=(
 'https://unpkg.com/react@18/umd/react.development.js',
 'https://unpkg.com/react-dom@18/umd/react-dom.development.js',
 'https://unpkg.com/@babel/standalone/babel.min.js',
 'https://unpkg.com/@supabase/supabase-js@2',
 'https://cdn.jsdelivr.net/npm/chart.js',
 'https://cdn.jsdelivr.net/npm/dompurify@3/dist/purify.min.js',
)
CACHE=Path(tempfile.gettempdir())/'bf-browser-public-libraries'
def asset_path(url):return CACHE/(hashlib.sha256(url.encode()).hexdigest()+'.js')
def main():
    CACHE.mkdir(exist_ok=True)
    for url in ASSETS:
        path=asset_path(url)
        if not path.exists():
            with urlopen(url,timeout=30) as response:path.write_bytes(response.read())
    print('Public browser library cache ready; UI tests will make no external requests.')
if __name__=='__main__':main()
