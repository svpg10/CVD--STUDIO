"use client";
import { useStore } from "@/lib/store";
import { PhysicsForm } from "../pages/PhysicsForm";

export function PhysicsQuick() {
  return <div className="tree" data-testid="physics-quick"><PhysicsForm compact /></div>;
}
