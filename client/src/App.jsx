import { BrowserRouter, Routes, Route, Navigate, Link } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import Login from "./pages/Login";
import AdminDashboard from "./pages/AdminDashboard";
import Timetable from "./pages/Timetable";

function NavBar() {
  const { user, logout } = useAuth();
  return (
    <nav className="bg-white border-b border-slate-200 px-8 py-3 flex items-center gap-4 text-sm">
      <span className="font-semibold text-ink">CTTGS</span>
      {user.role === "admin" && <Link to="/admin" className="text-slate hover:text-ink">Subjects</Link>}
      <Link to="/timetable" className="text-slate hover:text-ink">Timetable</Link>
      <span className="ml-auto text-slate">{user.name} · {user.role}</span>
      <button onClick={logout} className="text-accent">Log out</button>
    </nav>
  );
}

function ProtectedRoute({ children, roles }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) return <Navigate to="/timetable" replace />;
  return (
    <>
      <NavBar />
      {children}
    </>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route
            path="/admin"
            element={
              <ProtectedRoute roles={["admin"]}>
                <AdminDashboard />
              </ProtectedRoute>
            }
          />
          <Route
            path="/timetable"
            element={
              <ProtectedRoute roles={["admin", "faculty", "student"]}>
                <Timetable />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
