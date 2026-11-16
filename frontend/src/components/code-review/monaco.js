// Monaco(VS Code 편집기)를 CDN 에서 한 번만 읽는다. 코드 수정 탭을 열 때만 불러와서 다른 탭 속도에는 영향이 없다.
const VS = "https://cdn.jsdelivr.net/npm/monaco-editor@0.52.2/min/vs";
let promise;

export function loadMonaco() {
  if (window.monaco) return Promise.resolve(window.monaco);
  promise ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = `${VS}/loader.js`;
    script.onload = () => {
      window.MonacoEnvironment = {
        getWorkerUrl: () =>
          URL.createObjectURL(new Blob(
            [`self.MonacoEnvironment={baseUrl:"${VS.slice(0, -2)}"};importScripts("${VS}/base/worker/workerMain.js");`],
            { type: "text/javascript" },
          )),
      };
      window.require.config({ paths: { vs: VS } });
      window.require(["vs/editor/editor.main"], () => resolve(window.monaco), reject);
    };
    script.onerror = () => reject(new Error("Monaco 를 불러오지 못했습니다 (인터넷 연결 확인)"));
    document.head.appendChild(script);
  });
  return promise;
}
