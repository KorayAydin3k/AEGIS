# Research source integrity

Run `.venv/bin/python -m aegis.source_integrity` from the repository root. The release script and pytest suite also exercise this check. It compares published report bytes with the recorded digests, then verifies declared source paths and their current contents. Auto studies share one source inventory. The source contract lists required paths so an omitted entry fails verification. Update the contract when registering new studies or changing source dependencies.

The SBA 2022 recording helper was shared with the 2023 study. The initial lineage file remains historical. Batch 68 runs the existing recorder in an isolated archive of the candidate commit and saves a separate `reports/sba-holdout-2022.current-source.json`. The recorder checks parsed JSON equality. The receipt binds the historical manifest digest, report bytes, model inputs, cohort, dataset hashes and replay revision. Only the recording helper may differ between these source sets. The revision identifies the source checkout before the receipt commit.

A dashboard replay match concerns the published artifact. The release check covers current declared files. Neither verifies a signature, exhaustively discovers dependencies or retrains all studies. A new source mismatch warrants investigation and a fresh replay before accepting new evidence. Do not edit historical hashes to clear a failure.
