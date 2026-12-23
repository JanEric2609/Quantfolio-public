import { useTx } from "../../lib/pageText";
import { Outlet } from "react-router-dom";
import { PageHeader } from "../../components/composed/PageHeader";
import { SettingsNav, SettingsPagePicker } from "./components/SettingsNav";

export function SettingsLayout() {
  const tx = useTx();
  return (
    <div className="space-y-6">
      <PageHeader title={tx("Control Center")} />
      <div className="lg:hidden">
        <SettingsPagePicker />
      </div>
      <div className="grid gap-10 lg:grid-cols-[16.5rem_minmax(0,1fr)]">
        <aside className="hidden lg:block">
          <div className="sticky top-4 max-h-[calc(100vh-2rem)] overflow-y-auto">
            <SettingsNav />
          </div>
        </aside>
        <div className="min-w-0 max-w-5xl pb-16">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
