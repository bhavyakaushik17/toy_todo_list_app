import { useState } from 'react';
import { updateTodo, deleteTodo } from './api';
import './TodoItem.css';

export default function TodoItem({ todo, taskNumber, onUpdated, onDeleted }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  async function handleToggle() {
    setLoading(true);
    setError(null);
    try {
      await updateTodo(todo.id, { completed: !todo.completed });
      onUpdated?.();
    } catch (err) {
      setError(err.response?.data?.detail || err.message || 'Update failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleDelete() {
    setLoading(true);
    setError(null);
    try {
      await deleteTodo(todo.id);
      onDeleted?.();
    } catch (err) {
      setError(err.response?.data?.detail || err.message || 'Delete failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <li className={`todo-item ${todo.completed ? 'completed' : ''}`}>
      <span className="todo-item-number" aria-hidden="true">{taskNumber}.</span>
      <input
        type="checkbox"
        checked={todo.completed}
        onChange={handleToggle}
        disabled={loading}
        aria-label={`Mark task ${taskNumber} "${todo.title}" as ${todo.completed ? 'incomplete' : 'complete'}`}
      />
      <span className="todo-title">{todo.title}</span>
      <button
        type="button"
        className="todo-delete"
        onClick={handleDelete}
        disabled={loading}
        aria-label={`Delete task ${taskNumber} "${todo.title}"`}
      >
        Delete
      </button>
      {error && <p className="todo-item-error">{error}</p>}
    </li>
  );
}
