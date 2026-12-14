import { useCallback, useEffect, useState } from "react";
import { LOGGED_OUT_EVENT, listStyles, logout, me } from "./api.js";
import ConvertPage from "./pages/ConvertPage.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import StylesPage from "./pages/StylesPage.jsx";
import WritePage from "./pages/WritePage.jsx";

/**
 * Top-level layout.
 * Logged out: the login / create-account card.
 * Logged in: three tabs.
 *  - "Convert": notes photos + assignment file -> handwritten pages -> PDF.
 *  - "Write": pick a style, type text, see a live preview, download.
 *  - "My handwriting": upload scans to create styles, browse and delete them.
 * The style list lives here so both pages share it.
 */
export default function App() {
  const [user, setUser] = useState(undefined); // undefined = still checking, null = logged out
  const [tab, setTab] = useState("convert");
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
      if (e.status !== 401) setLoadError(`Can't load your styles (${e.message}).`);
    }
  }, []);

  // On start: are we already logged in (cookie from an earlier visit)?
  useEffect(() => {
    me()
      .then(setUser)
      .catch((e) => {
        setUser(null);
        if (e.status !== 401) setLoadError(`Can't reach the backend (${e.message}). Is uvicorn running on port 8000?`);
      });
  }, []);

  // Any 401 (e.g. the login expired) sends us back to the login screen.
  useEffect(() => {
    const onLoggedOut = () => setUser(null);
    window.addEventListener(LOGGED_OUT_EVENT, onLoggedOut);
    return () => window.removeEventListener(LOGGED_OUT_EVENT, onLoggedOut);
  }, []);

  useEffect(() => {
    if (user) refresh();
    else {
      setStyles([]);
      setSelectedId("");
    }
  }, [user, refresh]);

  async function doLogout() {
    await logout();
    setUser(null);
    setTab("convert");
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          WriteLike <span>AI</span>
        </div>
        {user && (
          <>
            <nav>
              <button className={tab === "convert" ? "active" : ""} onClick={() => setTab("convert")}>
                Convert
              </button>
              <button className={tab === "write" ? "active" : ""} onClick={() => setTab("write")}>
                Write
              </button>
              <button className={tab === "styles" ? "active" : ""} onClick={() => setTab("styles")}>
                My handwriting
              </button>
            </nav>
            <div className="account">
              <span className="muted small">{user.email}</span>
              <button className="btn small" onClick={doLogout}>
                Log out
              </button>
            </div>
          </>
        )}
      </header>

      {loadError && <div className="alert error">{loadError}</div>}

      <main>
        {user === undefined ? null : user === null ? (
          <LoginPage
            onLoggedIn={(u) => {
              setLoadError("");
              setUser(u);
            }}
          />
        ) : tab === "convert" ? (
          <ConvertPage styles={styles} refresh={refresh} selectedId={selectedId} onSelect={setSelectedId} />
        ) : tab === "write" ? (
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
