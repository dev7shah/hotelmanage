import { ArrowUpRight, ConciergeBell, LayoutGrid } from "lucide-react";
import { Link } from "react-router-dom";

export function DemoPage() {
  return (
    <main className="min-h-dvh bg-[#faf9f7] px-5 py-16 sm:py-24">
      <div className="mx-auto max-w-2xl">
        <h1 className="text-3xl font-semibold tracking-tight">Butler demo</h1>
        <p className="mt-2 max-w-md text-sm leading-relaxed text-zinc-600">
          Use the fictional hotel to try housekeeping operations or send a request from the guest room.
        </p>
        <div className="mt-7 grid gap-3 sm:grid-cols-2">
          <Link to="/staff" className="rounded-2xl border border-zinc-200 bg-white p-6 hover:border-zinc-500">
            <div className="flex justify-between"><LayoutGrid aria-hidden="true" /><ArrowUpRight aria-hidden="true" /></div>
            <h2 className="mt-5 font-semibold">Staff workspace</h2>
            <p className="mt-1 text-sm text-zinc-600">Room board and request inbox</p>
          </Link>
          <Link to="/guest?demo=1" className="rounded-2xl border border-[#513b45] bg-[#39252f] p-6 text-white hover:bg-[#503342]">
            <div className="flex justify-between"><ConciergeBell aria-hidden="true" /><ArrowUpRight aria-hidden="true" /></div>
            <h2 className="mt-5 font-semibold">Guest portal demo</h2>
            <p className="mt-1 text-sm text-[#e4d3dc]">Try the in-room service tablet</p>
          </Link>
        </div>
      </div>
    </main>
  );
}
