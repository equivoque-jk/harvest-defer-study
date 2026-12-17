"""Entry point for the immutable G audit. Explicitly supply its missing code directory."""
from pathlib import Path
import hashlib,json
import audit_g
audit_g.CODE=Path('experiment_g')
if __name__=='__main__':
    lock=json.loads((audit_g.G/'analysis_lock.json').read_text())
    for path,expected in lock['files'].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=expected:
            raise ValueError("Locked file changed: "+path)
    audit_g.main()
