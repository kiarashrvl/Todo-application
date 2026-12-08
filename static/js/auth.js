let currentUser;
let fetchPromise;

export async function getCurrentUser() {
  if (currentUser) return currentUser;

  if (fetchPromise) return fetchPromise;

  const token = localStorage.getItem("access_token");
  if (!token) return;

  fetchPromise = (async () => {
    try {
      const response = await fetch("/api/users/me", {
        headers: {
          Authorization: `Bearer ${token}`,
        },
      });

      if (response.ok) {
        currentUser = await response.json();
        return currentUser;
      }

      localStorage.removeItem("access_token");
      return;
    } catch (err) {
      console.error("Error fetching current user:", err);
      return;
    } finally {
      fetchPromise = null;
    }
  })();

  return fetchPromise;
}

export function logOut() {
  window.clearTodoFlash();
  localStorage.removeItem("access_token");
  currentUser = null;
  window.location.replace("/login");
}
