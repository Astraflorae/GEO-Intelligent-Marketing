import { Link } from "react-router";
import { MonitorTasks } from "./MonitorTasks";

export function MonitorTasksPage() {
  return (
    <div>
      <Link to="/monitors" className="text-sm text-pine">
        返回监测
      </Link>
      <div className="mt-6">
        <MonitorTasks />
      </div>
    </div>
  );
}
