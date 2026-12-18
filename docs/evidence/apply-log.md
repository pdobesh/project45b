# Apply log

Written by `tools/apply.py` (owner's machine). The pipeline writes its apply records to the job summary.

| UTC | Root | Commit | Caller | Changes | Break-glass reason |
|---|---|---|---|---|---|
| 2026-12-15T16:54:35Z | bootstrap/ci | 0d43bf92e266 | arn:aws:iam::<account-id>:user/tf-admin | 9 to add, 0 to change, 0 to destroy |  |
| 2026-12-15T19:05:43Z | bootstrap/ci | ca2b79cd8064 | arn:aws:iam::<account-id>:user/tf-admin | 0 to add, 2 to change, 0 to destroy |  |
| 2026-12-16T16:16:46Z | bootstrap/ci | b5096bab0a33 | arn:aws:iam::<account-id>:user/tf-admin | 7 to add, 0 to change, 0 to destroy |  |
| 2026-12-16T18:27:15Z | bootstrap/ci | b5096bab0a33 (uncommitted changes) | arn:aws:iam::<account-id>:user/tf-admin | FAILED after plan: 2 to add, 0 to change, 0 to destroy |  |
| 2026-12-16T19:09:05Z | bootstrap/ci | 78439eb847a0 | arn:aws:iam::<account-id>:user/tf-admin | FAILED after plan: 2 to add, 2 to change, 0 to destroy |  |
| 2026-12-16T19:33:30Z | bootstrap/ci | 71503bfafc26 (uncommitted changes) | arn:aws:iam::<account-id>:user/tf-admin | 2 to add, 0 to change, 0 to destroy |  |
| 2026-12-18T14:43:57Z | bootstrap/ci | d618635d6b9d | arn:aws:iam::<account-id>:user/tf-admin | 0 to add, 0 to change, 9 to destroy |  |
