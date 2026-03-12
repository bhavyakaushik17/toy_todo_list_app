import TodoItem from './TodoItem';
import './TodoList.css';

export default function TodoList({ todos, onRefresh }) {
  if (todos.length === 0) {
    return <p className="todo-list-empty">No todos yet. Add one above.</p>;
  }

  return (
    <ul className="todo-list">
      {todos.map((todo, index) => (
        <TodoItem
          key={todo.id}
          todo={todo}
          taskNumber={index + 1}
          onUpdated={onRefresh}
          onDeleted={onRefresh}
        />
      ))}
    </ul>
  );
}
