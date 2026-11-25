import ReactDOM from "react-dom/client";
import App from "./App";

// 不用 StrictMode：开发模式下 effect 会跑两次，foliate-view 会被建/毁两次，
// 分页统计翻倍。D1 先保证测量可信，后续用显式 handle 管理生命周期。
ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(<App />);
