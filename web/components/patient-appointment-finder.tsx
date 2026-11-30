"use client";

import { FormEvent, useMemo, useState } from "react";
import { Activity, Baby, Bone, Brain, Ear, Eye, HeartPulse, LoaderCircle, MapPin, Search, ShieldPlus, Stethoscope, CalendarDays, CheckCircle2 } from "lucide-react";

const specialties = [
  "General Physician", "Dermatology", "Obstetrics & Gynecology", "Orthopaedics",
  "ENT", "Neurology", "Cardiology", "Urology", "Gastroenterology", "Psychiatry",
  "Paediatrics", "Pulmonology", "Endocrinology", "Nephrology", "Ophthalmology",
  "Infectious Disease", "Medical Oncology", "Dentistry",
];
type Doctor = { doctor_id: string; name: string; specialties: string[]; available_slots: string[] };
const specialtyIcons: Record<string, typeof Stethoscope> = {
  "General Physician": Stethoscope, "Dermatology": Activity, "Obstetrics & Gynecology": Baby,
  "Orthopaedics": Bone, "ENT": Ear, "Neurology": Brain, "Cardiology": HeartPulse,
  "Urology": Activity, "Gastroenterology": Activity, "Psychiatry": Brain, "Paediatrics": Baby,
  "Pulmonology": Activity, "Endocrinology": Activity, "Nephrology": Activity,
  "Ophthalmology": Eye, "Infectious Disease": ShieldPlus, "Medical Oncology": ShieldPlus, "Dentistry": Activity,
};
function formatSlot(value: string) {
  const date = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + "Z");
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
function toApiDate(value: string) {
  const normalized = /[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + "Z";
  return new Date(normalized).toISOString();
}

export function PatientAppointmentFinder() {
  const [specialty, setSpecialty] = useState("");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [searched, setSearched] = useState(false);
  const [selected, setSelected] = useState<{ doctor: Doctor; slot: string } | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [booking, setBooking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const visibleDoctors = useMemo(() => doctors.map(doctor => ({
    ...doctor,
    slots: doctor.available_slots.filter(slot => slot.slice(0, 10) === date),
  })).filter(doctor => doctor.slots.length > 0), [doctors, date]);

  async function searchDoctors(event?: FormEvent, selectedSpecialty = specialty) {
    event?.preventDefault();
    setBusy(true); setError(""); setNotice(""); setSelected(null); setSearched(true);
    try {
      const response = await fetch("/api/backend/api/v1/clinic/chat", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({
          intent: "find_doctor",
          message: selectedSpecialty ? "Find a doctor for " + selectedSpecialty : "Find available doctors in my clinic",
          specialty: selectedSpecialty || null,
        }), cache: "no-store",
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) throw new Error(data?.detail || "Unable to search your clinic directory.");
      setDoctors(data.doctors || []);
      if (!(data.doctors || []).length) setNotice(data.answer || "No doctors are currently available in your clinic.");
    } catch (cause) {
      setDoctors([]);
      setError(cause instanceof Error ? cause.message : "Unable to search doctors.");
    } finally { setBusy(false); }
  }

  async function bookAppointment() {
    if (!selected || booking) return;
    setBooking(true); setError(""); setNotice("");
    try {
      const response = await fetch("/api/backend/api/v1/clinic/chat", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({
          intent: "book_appointment",
          message: "Book my selected clinic appointment",
          specialty: specialty || null,
          doctor_id: selected.doctor.doctor_id,
          preferred_at: toApiDate(selected.slot),
          reason: reason.trim() || "Consultation",
        }), cache: "no-store",
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) throw new Error(data?.detail || "Unable to book this appointment.");
      if (!data.booked) throw new Error(data.answer || "That slot is no longer available. Please search again.");
      setNotice(data.answer || "Your appointment has been confirmed.");
      setSelected(null); setReason("");
      await searchDoctors();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to book appointment.");
    } finally { setBooking(false); }
  }

  return <>
    <section className="sd-workspace-panel">
      <h2><Stethoscope size={18}/> Find a doctor in your clinic</h2>
      <p className="sd-workspace-note">Search uses your linked clinic’s active doctor directory and published availability. No sample doctors or invented time slots are shown.</p>
      <form className="sd-workspace-form" onSubmit={searchDoctors} noValidate>
        <label>Specialty
          <select value={specialty} onChange={event => setSpecialty(event.target.value)}>
            <option value="">All specialties</option>
            {specialties.map(item => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <label>Appointment date
          <input type="date" min={new Date().toISOString().slice(0, 10)} value={date} onChange={event => setDate(event.target.value)}/>
        </label>
        <button type="submit" disabled={busy}><Search size={15}/>{busy ? "Searching…" : "Find available doctors"}</button>
      </form>
    </section>

    {error && <div role="alert" className="sd-workspace-alert error">{error}</div>}
    {notice && <div role="status" className="sd-workspace-alert success"><CheckCircle2 size={15}/>{notice}</div>}

    <section className="sd-workspace-panel">
      <div className="sd-workspace-panel-head">
        <h2>{searched ? "Available doctors and time slots" : "Browse specialties"}</h2>
        <span>{visibleDoctors.length} available on {date}</span>
      </div>
      {!searched ? <div className="sd-specialty-grid">
        {specialties.map(item => { const SpecialtyIcon = specialtyIcons[item] || Stethoscope; return <button type="button" key={item} className={specialty === item ? "active" : ""} onClick={() => { setSpecialty(item); void searchDoctors(undefined, item); }}><SpecialtyIcon size={18}/>{item}</button>; })}
      </div> : busy ? <div className="sd-workspace-note"><LoaderCircle className="inline animate-spin" size={15}/> Loading live availability…</div> : !visibleDoctors.length ? <div className="sd-workspace-note">No published appointment slots match this date. Try another date or specialty, or contact your clinic.</div> : <div className="sd-doctor-results">
        {visibleDoctors.map(doctor => <article className="sd-doctor-result" key={doctor.doctor_id}>
          <span className="sd-doctor-avatar"><Stethoscope size={21}/></span>
          <div className="min-w-0"><b>{doctor.name}</b><small>{doctor.specialties.join(" · ") || "Clinic doctor"}</small><small><MapPin size={12}/>Your linked clinic</small>
            <div className="mt-3 flex flex-wrap gap-2">{doctor.slots.map(slot => <button key={slot} type="button" onClick={() => setSelected({ doctor, slot })} className={"rounded-lg border px-3 py-2 text-xs font-semibold " + (selected?.doctor.doctor_id === doctor.doctor_id && selected.slot === slot ? "border-indigo-600 bg-indigo-50 text-indigo-700" : "border-slate-200 bg-white text-slate-700 hover:border-indigo-300") }><CalendarDays size={12} className="mr-1 inline"/>{formatSlot(slot)}</button>)}</div>
          </div>
        </article>)}
      </div>}
    </section>

    {selected && <section className="sd-workspace-panel">
      <h2>Confirm appointment request</h2>
      <p className="sd-workspace-note">Selected {selected.doctor.name} · {formatSlot(selected.slot)}. The clinic will reserve the slot only after the booking request is accepted.</p>
      <form className="sd-workspace-form" onSubmit={event => { event.preventDefault(); void bookAppointment(); }}>
        <label className="wide">Reason for visit (optional)
          <textarea maxLength={1000} value={reason} onChange={event => setReason(event.target.value)} placeholder="Brief reason for your visit"/>
        </label>
        <button type="submit" disabled={booking}>{booking ? "Confirming…" : "Confirm appointment"} </button>
      </form>
    </section>}
  </>;
}
