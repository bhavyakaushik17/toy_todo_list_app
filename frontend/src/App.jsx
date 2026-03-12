import { useState, useEffect } from 'react';
import { getTodos } from './api';
import AddTodo from './AddTodo';
import TodoList from './TodoList';
import AgentChat from './AgentChat';
import './App.css';

function App() {
  const [todos, setTodos] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  async function fetchTodos() {
    try {
      const data = await getTodos();
      setTodos(data);
      setError(null);
    } catch (err) {
      const detail = err.response?.data?.detail;
      const msg = Array.isArray(detail) ? JSON.stringify(detail) : (detail || err.message || 'Failed to load todos');
      setError(msg);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchTodos();
  }, []);

  return (
    <div className="app">
      <h1>Todo</h1>
      <AddTodo onAdded={fetchTodos} />
      {loading ? (
        <p className="loading">Loading…</p>
      ) : error ? (
        <p className="error">{error}</p>
      ) : (
        <TodoList todos={todos} onRefresh={fetchTodos} />
      )}
      <AgentChat onDone={fetchTodos} />
    </div>
  );
}

export default App;
