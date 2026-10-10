import { createContext, useContext, useEffect, useState } from "react";
import api from "../api/axios";
import { connectSocket, disconnectSocket } from "../api/socket";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    const raw = localStorage.getItem("cttgs_user");
    return raw ? JSON.parse(raw) : null;
  });

  // Socket lives in state so pages re-subscribe once it exists (fixes lost
  // listeners after login / page refresh).
  const [socket, setSocket] = useState(null);

  useEffect(() => {
    const token = localStorage.getItem("cttgs_token");
    if (!token || !user) {
      setSocket(null);
      return;
    }
    setSocket(connectSocket(token));
    return () => disconnectSocket();
  }, [user?.id]);

  async function login(email, password) {
    const res = await api.post("/auth/login", { email, password });
    const { token, user: loggedInUser } = res.data.data;
    localStorage.setItem("cttgs_token", token);
    localStorage.setItem("cttgs_user", JSON.stringify(loggedInUser));
    setUser(loggedInUser);
    return loggedInUser;
  }

  function logout() {
    localStorage.removeItem("cttgs_token");
    localStorage.removeItem("cttgs_user");
    disconnectSocket();
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ user, socket, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
