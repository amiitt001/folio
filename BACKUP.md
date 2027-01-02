# Move research to a fresh Folio workspace

Run these commands from the project root with Folio stopped. Backups contain
**private, unencrypted text**, including questions, quotes and matched passages.
Keep them outside the repository and use only trusted local backups. Anything
you typed into a question is included. Configuration secrets, model files,
embeddings and PDFs are excluded.

```sh
python backup.py export ~/research.json
DATA=data-new python db.py
DATA=data-new python backup.py restore ~/research.json
```

Choose an unused directory for data-new. Initializing the new index with db.py
requires the usual Folio setup. The backup commands themselves run offline
using only Python's standard library. Set DATA to select another source or
target directory (default data). Start Folio with the same DATA after restore.

Export refuses to replace a file. Restore accepts version 1 JSON only and
requires an initialized database containing just the empty General research
thread. Validation and transactional writes protect against partial imports.

Citations use document code and provision number. Folio checks the title,
saved passage, primary quote and a digest of the provision body captured at
export. Changed or missing sources keep the historical text without a link.
Review these warnings before relying on a citation. A source missing at the
first export cannot be verified from a digest later.
