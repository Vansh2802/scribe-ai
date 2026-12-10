import { useCallback, useEffect, useState } from "react";
import { listStyles } from "./api.js";
import StylesPage from "./pages/StylesPage.jsx";
import WritePage from "./pages/WritePage.jsx";

/**
 * Top-level layout: two tabs.
 *  - "Write": pick a style, type text, see a live preview, download.
 *  - "My handwriting": upload scans to create styles, browse and delete them.
 * The style list lives here so both pages share it.
 */
export default function App() {
  const [tab, setTab] = useState("write");
  const [styles, setStyles] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [loadError, setLoadError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const list = await listStyles();
      setStyles(list);
      setLoadError("");
      // keep the selection valid: default to the newest style
      setSelectedId((cur) => (list.some((s) => s.style_id === cur) ? cur : list[0]?.style_id || ""));
    } catch (e) {
      setLoadError(`Can't reach the backend (${e.message}). Is uvicorn running on port 8000?`);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          WriteLike <span>AI</span>
        </div>
        <nav>
          <button className={tab === "write" ? "active" : ""} onClick={() => setTab("write")}>
            Write
          </button>
          <button className={tab === "styles" ? "active" : ""} onClick={() => setTab("styles")}>
            My handwriting
          </button>
        </nav>
      </header>

      {loadError && <div className="alert error">{loadError}</div>}

      <main>
        {tab === "write" ? (
          <WritePage
            styles={styles}
            selectedId={selectedId}
            onSelect={setSelectedId}
            goToStyles={() => setTab("styles")}
          />
        ) : (
          <StylesPage
            styles={styles}
            refresh={refresh}
            onUseStyle={(id) => {
              setSelectedId(id);
              setTab("write");
            }}
          />
        )}
      </main>
    </div>
  );
}
