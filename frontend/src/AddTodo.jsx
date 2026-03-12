import { useState } from 'react';
import { createTodo } from './api';
import './AddTodo.css';

export default function AddTodo({ onAdded }) {
  const [title, setTitle] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    const trimmed = title.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    try {
      await createTodo(trimmed);
      setTitle('');
      onAdded?.();
    } catch (err) {
      setError(err.response?.data?.detail || err.message || 'Failed to add todo');
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="add-todo" onSubmit={handleSubmit}>
      <input
        type="text"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        placeholder="What to do?"
        disabled={loading}
        autoFocus
      />
      <button type="submit" disabled={loading || !title.trim()}>
        {loading ? '…' : 'Add'}
      </button>
      {error && <p className="add-todo-error">{error}</p>}
    </form>
  );
}
