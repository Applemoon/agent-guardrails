# Create the replacement before deleting the original

Create and verify the replacement before deleting the original in any move, rename or in-file
replacement. Parallel calls count: the removal waits for the copy, a hook's script for the hook's
removal.

- If removal is denied during an instruction move, undo your addition and keep the original.
- Before a wholesale rewrite, commit the current version if authorized, otherwise copy it aside.
