<script lang="ts">
  import DiffView from '../DiffView.svelte'

  // Fixed sample for `#/diff-demo` (removed again in 807): a normal file, a rename, a binary file, a new file with no final newline, a 500-line file and a very long line.
  const long = 'x = ' + "'word ' * 3 + ".repeat(40) + "'end'"
  const big = Array.from({ length: 500 }, (_, i) => `+line ${i + 1} of a generated file`).join('\n')
  const text = `diff --git a/src/app.py b/src/app.py
index 1111111..2222222 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1,6 +1,7 @@ import os
 def main():
-    print("old")
+    print("new")
+    print("added")
     return 0
 
 def long():
-    pass
+    ${long}
diff --git a/docs/old.md b/docs/guide.md
similarity index 100%
rename from docs/old.md
rename to docs/guide.md
diff --git a/web/logo.png b/web/logo.png
index 3333333..4444444 100644
Binary files a/web/logo.png and b/web/logo.png differ
diff --git a/NOTES b/NOTES
new file mode 100644
index 0000000..5555555
--- /dev/null
+++ b/NOTES
@@ -0,0 +1 @@
+no newline here
\\ No newline at end of file
diff --git a/gen/big.txt b/gen/big.txt
new file mode 100644
index 0000000..6666666
--- /dev/null
+++ b/gen/big.txt
@@ -0,0 +1,500 @@
${big}
`
  let cut = $state(false)
</script>

<div class="page">
  <p class="bar">Diff view demo · <label><input type="checkbox" bind:checked={cut} /> truncated</label></p>
  <DiffView {text} truncated={cut} />
</div>

<style>
  .page { padding: 12px 16px; overflow: auto; height: 100%; }
  .bar { margin: 0 0 10px; color: var(--fgd); }
</style>
