// Click-to-try examples. Each one fills the question, the output type and the Schema Studio.
export const EXAMPLES = [
  {
    icon: "◆",
    tag: "SQL · JOIN",
    title: "Paid above their department average",
    question: "Show the name of employees whose salary is greater than their department's average salary.",
    output: "sql",
    tables: [
      { name: "employees", cols: "emp_id, name, dept_id, salary, experience" },
      { name: "department", cols: "dept_id, dept_average_salary" },
    ],
  },
  {
    icon: "▲",
    tag: "SQL · WINDOW",
    title: "Top 3 products per category",
    question: "For each category, list the top 3 products by total revenue with their rank.",
    output: "sql",
    tables: [
      { name: "products", cols: "product_id, name, category" },
      { name: "order_items", cols: "order_id, product_id, quantity, unit_price" },
    ],
  },
  {
    icon: "●",
    tag: "PYTHON · PANDAS",
    title: "Monthly revenue with pandas",
    question: "Write pandas code that loads orders.csv and shows total revenue per month, sorted by month.",
    output: "python",
    tables: [{ name: "orders", cols: "order_id, customer_id, order_date, amount" }],
  },
  {
    icon: "■",
    tag: "SQL · CLEANUP",
    title: "Find duplicate emails",
    question: "Find all duplicate email addresses and how many times each appears.",
    output: "sql",
    tables: [{ name: "users", cols: "id, email, created_at" }],
  },
];

export const PLACEHOLDERS = [
  "Employees paid above their department average…",
  "Total sales per region for the last 30 days…",
  "Pandas code to merge customers and orders…",
  "Customers who never placed an order…",
  "Running total of revenue by month…",
];
