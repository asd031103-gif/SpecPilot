import { zip } from "fflate";

// ai-backend/specpilot/config.py 의 CODE_EXTENSIONS / IGNORE_DIRS / IGNORE_FILES / IGNORE_SUFFIXES 와 맞춘다.
// 서버도 압축을 푼 뒤 같은 기준으로 다시 거르므로, 여기서는 업로드 용량을 줄이는 역할이다.
const CODE_EXTENSIONS = new Set([
  ".java", ".kt", ".py", ".js", ".jsx", ".ts", ".tsx", ".xml", ".sql", ".go", ".cs", ".jsp", ".html", ".vue",
  ".properties", ".yml", ".yaml", ".json",
  ".css", ".scss",
]);
const IGNORE_DIRS = new Set([
  ".git", ".svn", "node_modules", "target", "build", "dist", "out", "bin", ".gradle", ".mvn",
  ".venv", "venv", "__pycache__", ".idea", ".vscode", "coverage", ".next",
]);

const IGNORE_FILES = new Set([
  "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "composer.lock", "Gemfile.lock", "poetry.lock", "Cargo.lock",
]);
const IGNORE_SUFFIXES = [".min.js", ".min.css", ".map", ".d.ts"];
// 확장자로는 걸러지지만 서버가 Spring 프로젝트인지 알아보는 데 필요한 빌드 파일 (spring_indexer.is_spring_project)
const BUILD_FILES = new Set(["build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"]);

const extensionOf = (name) => {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
};

function isCodePath(path) {
  const parts = path.split("/");
  const name = parts[parts.length - 1];
  if (parts.slice(0, -1).some((part) => IGNORE_DIRS.has(part))) return false;
  if (BUILD_FILES.has(name)) return true;
  if (IGNORE_FILES.has(name) ||IGNORE_SUFFIXES.some((suffix) => name.toLowerCase().endsWith(suffix))) return false;
  return CODE_EXTENSIONS.has(extensionOf(name));
}

// [{ path: "my-app/src/App.jsx", file }] → 코드 파일만 남기고, 맨 위 폴더 이름은 떼어 낸다.
// 판정 근거가 "my-app/src/App.jsx" 가 아니라 "src/App.jsx" 로 나오게 하기 위해서다.
export function selectCodeFiles(entries) {
  const root = entries[0]?.path.split("/")[0] ?? "";
  const sameRoot = entries.length > 0 && entries.every((e) => e.path.startsWith(`${root}/`));
  const files = entries
    .map(({ path, file }) => ({ path: sameRoot ? path.slice(root.length + 1) : path, file }))
    .filter(({ path }) => isCodePath(path));
  return {
    folderName: sameRoot ? root : "",
    files,
    totalBytes: files.reduce((sum, { file }) => sum + file.size, 0),
  };
}

// <input webkitdirectory> 로 고른 파일 목록
export function entriesFromInput(fileList) {
  return [...fileList].map((file) => ({ path: file.webkitRelativePath || file.name, file }));
}

// 끌어다 놓은 폴더를 재귀로 읽는다. node_modules 같은 폴더는 들어가지도 않는다.
export async function entriesFromDrop(dataTransfer) {
  // 드롭 이벤트가 끝나면 items 를 못 읽으므로 await 전에 엔트리를 꺼내 둔다
  const roots = [...dataTransfer.items]
    .map((item) => item.webkitGetAsEntry?.())
    .filter(Boolean);

  const entries = [];
  const walk = async (entry, prefix) => {
    if (entry.isFile) {
      const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
      entries.push({ path: prefix + entry.name, file });
      return;
    }
    if (prefix && IGNORE_DIRS.has(entry.name)) return;
    const reader = entry.createReader();
    let batch;
    do {
      // readEntries 는 한 번에 일부만 돌려주므로 빈 배열이 나올 때까지 반복한다
      batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
      for (const child of batch) await walk(child, `${prefix}${entry.name}/`);
    } while (batch.length > 0);
  };

  for (const root of roots) await walk(root, "");
  return entries;
}

export async function zipCodeFiles(files) {
  const data = {};
  for (const { path, file } of files) {
    data[path] = new Uint8Array(await file.arrayBuffer());
  }
  const bytes = await new Promise((resolve, reject) =>
    zip(data, { level: 6 }, (err, out) => (err ? reject(err) : resolve(out)))
  );
  return new File([bytes], "code.zip", { type: "application/zip" });
}

export function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
