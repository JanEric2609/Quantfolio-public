import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { GraduationCap } from "lucide-react";
import { PageHeader } from "../../components/composed/PageHeader";
import { TabNav } from "../../components/composed/TabNav";
import { fill, useTx } from "../../lib/pageText";
import { Story } from "./Story";
import { System } from "./System";
import { Evidence } from "./Evidence";
import { Interview } from "./Interview";
import { loadProgress, saveProgress, type LearnState } from "./progress";
import { BetaLesson, ReturnsLesson, VolatilityLesson } from "./lessons";
import { EProcessLesson, MonteCarloLesson, MultipleTestingLesson, NeweyWestLesson, ShrinkageLesson, TStatLesson, TaxLesson, WalkForwardLesson } from "./lessons2";
import { CrashGuard, HitRate, Ladder, LongRun, MonthlyPlanStation, TaxStation, WhereMyMoney, WhyOnList } from "./stations";

const LESSONS = [ReturnsLesson, VolatilityLesson, BetaLesson, TStatLesson, NeweyWestLesson, MultipleTestingLesson, WalkForwardLesson, EProcessLesson, ShrinkageLesson, MonteCarloLesson, TaxLesson];
const STATIONS = [WhereMyMoney, MonthlyPlanStation, LongRun, WhyOnList, HitRate, Ladder, CrashGuard, TaxStation];

const TABS = [
  { label: "The story", param: "story" },
  { label: "The system", param: "system" },
  { label: "Evidence", param: "evidence" },
  { label: "Interview Q&A", param: "interview" },
  { label: "Try it", param: "try" },
];

/** Hands-on stations on the reader's own data, then the maths lessons. */
function TryIt() {
  const tx = useTx();
  const [state, setState] = useState<LearnState>(loadProgress);
  const onAnswer = (id: string, value: number) => {
    const next = { ...state, answers: { ...state.answers, [id]: value }, done: { ...state.done, [id]: true } };
    setState(next);
    saveProgress(next);
  };
  const answered = Object.keys(state.done).length;
  return (
    <div className="space-y-5">
      <p className="text-xs text-text-muted" data-testid="learn-progress">{fill(tx("{n} answered. Saved in this browser only."), { n: answered })}</p>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {STATIONS.map((S, i) => <S key={i} state={state} onAnswer={onAnswer} />)}
      </div>
      <details className="rounded-2xl bg-surface p-5">
        <summary className="cursor-pointer text-sm font-semibold text-text-primary">{tx("The maths behind the numbers (11 lessons)")}</summary>
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
          {LESSONS.map((L, i) => <L key={i} state={state} onAnswer={onAnswer} />)}
        </div>
      </details>
    </div>
  );
}

/** Learn: explain Quantfolio in an interview. Story, system, evidence, likely questions, then hands-on. */
export function LearnPage() {
  const tx = useTx();
  const [params] = useSearchParams();
  const tab = params.get("tab") ?? "story";
  return (
    <div className="space-y-5">
      <PageHeader title={tx("Learn")} subtitle={tx("Explain Quantfolio in five minutes, then try it on your own data.")}
        icon={<GraduationCap className="h-6 w-6" />} />
      <TabNav tabs={TABS} ariaLabel="Learn sections" />
      {tab === "system" ? <System />
        : tab === "evidence" ? <Evidence />
        : tab === "interview" ? <Interview />
        : tab === "try" ? <TryIt />
        : <Story />}
    </div>
  );
}
