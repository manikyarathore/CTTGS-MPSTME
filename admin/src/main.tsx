import "./index.css";
import { theme } from "./lib/theme";
theme.apply();
import { StrictMode, Suspense, lazy, useState } from "react";
import { Loader } from "./components/Dots";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, ToastProvider, useAuth } from "./lib/app";
import { Shell } from "./components/Shell";
import { Spinner } from "./components/ui";
import { ChangePassword, Login } from "./pages/Login";
import Overview from "./pages/Overview";

const Data = lazy(() => import("./pages/Data"));
const Generate = lazy(() => import("./pages/Generate"));
const Timetables = lazy(() => import("./pages/Timetables"));
const Runs = lazy(() => import("./pages/Runs"));
const Users = lazy(() => import("./pages/Users"));
const Settings = lazy(() => import("./pages/Settings"));
const MyWeek = lazy(() => import("./pages/MyWeek"));
const FloorMap = lazy(() => import("./pages/FloorMap"));
const Staff = lazy(() => import("./pages/Staff"));

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, refetchOnWindowFocus: false } } });

function Intro() {
  const first = (() => { try { return !sessionStorage.getItem("tt_seen"); } catch { return false; } })();
  const [show, setShow] = useState(first);
  if (!show) return null;
  return <Loader onDone={() => { try { sessionStorage.setItem("tt_seen", "1"); } catch { /* ignore */ } setShow(false); }} />;
}

function Gate() {
  const { ready, authOn, me } = useAuth();
  if (!ready) return <div className="grid h-full place-items-center"><Spinner /></div>;
  if (authOn && !me) return <Login />;
  if (me?.must_change_password) return <ChangePassword />;
  return (
    <Shell>
      <Suspense fallback={<Spinner />}>
        <Routes>
          <Route path="/" element={me?.role === "dean" ? <Navigate to="/staff" replace /> : me && me.role !== "admin" ? <Navigate to="/me" replace /> : <Overview />} />
          <Route path="/staff" element={!me || me.role === "admin" || me.role === "dean" ? <Staff /> : <Navigate to="/me" replace />} />
          <Route path="/me" element={<MyWeek />} />
          <Route path="/map" element={<FloorMap />} />
          <Route path="/data" element={<Data />} />
          <Route path="/generate" element={<Generate />} />
          <Route path="/timetables" element={<Timetables />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/users" element={<Users />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </Shell>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <ToastProvider>
          <AuthProvider>
            <Intro />
            <Gate />
          </AuthProvider>
        </ToastProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
