"""Idempotent database seed script for Worker Safety AI (Step 2)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import Base, SessionLocal, engine
from app.models.entities import (
    Alert,
    Camera,
    Department,
    PpeRequirement,
    SafetyEvent,
    SafetyRule,
    Task,
    Worker,
    Zone,
)


def seed_database(db: Session) -> dict[str, int]:
    """Insert initial demonstration records without duplicating existing rows."""
    created_counts: dict[str, int] = {
        "departments": 0,
        "zones": 0,
        "cameras": 0,
        "tasks": 0,
        "ppe_requirements": 0,
        "workers": 0,
        "safety_rules": 0,
        "safety_events": 0,
        "alerts": 0,
    }

    dept_specs = [
        ("DEPT-01", "Production", "Primary CNC machining, hydraulic press lines, and precision bays."),
        ("DEPT-02", "Welding", "Structural arc welding cells and spark containment booths."),
        ("DEPT-03", "Assembly", "Sub-assembly torque stations and final inspection lines."),
        ("DEPT-04", "Warehouse", "High-bay pallet storage, forklift aisles, and dispatch staging."),
    ]
    dept_map: dict[str, Department] = {}
    for code, name, desc in dept_specs:
        dept = db.scalar(select(Department).where(Department.department_code == code))
        if not dept:
            dept = Department(department_code=code, department_name=name, description=desc, status="active")
            db.add(dept)
            db.flush()
            created_counts["departments"] += 1
        dept_map[name] = dept

    zone_specs = [
        ("ZN-P01", "Production Zone A", "Production", "CNC lathe and milling bay.", "machinery", {"warning_radius_m": 2.5, "critical_radius_m": 1.2, "risk_level": "High"}),
        ("ZN-P02", "Production Zone B", "Production", "Heavy hydraulic press perimeter.", "machinery", {"warning_radius_m": 2.8, "critical_radius_m": 1.4, "risk_level": "High"}),
        ("ZN-W01", "Welding Zone A", "Welding", "Arc welding booths and buffer lane.", "welding", {"warning_radius_m": 2.6, "critical_radius_m": 1.2, "risk_level": "High"}),
        ("ZN-W02", "Welding Zone B", "Welding", "Grinding and fume extraction cell.", "welding", {"warning_radius_m": 2.4, "critical_radius_m": 1.1, "risk_level": "Moderate"}),
        ("ZN-A01", "Assembly Zone A", "Assembly", "Semi-automated sub-assembly line.", "assembly", {"warning_radius_m": 2.0, "critical_radius_m": 1.0, "risk_level": "Low"}),
        ("ZN-A02", "Assembly Zone B", "Assembly", "Final torque check and packing.", "assembly", {"warning_radius_m": 2.0, "critical_radius_m": 1.0, "risk_level": "Low"}),
        ("ZN-S01", "Storage Zone A", "Warehouse", "Forklift circulation aisle and racks.", "warehouse", {"warning_radius_m": 3.2, "critical_radius_m": 1.5, "risk_level": "Moderate"}),
        ("ZN-S02", "Storage Zone B", "Warehouse", "Inbound unloading dock and staging.", "loading_dock", {"warning_radius_m": 3.5, "critical_radius_m": 1.5, "risk_level": "Moderate"}),
    ]
    zone_map: dict[str, Zone] = {}
    for code, name, dept_name, desc, ztype, cfg in zone_specs:
        zone = db.scalar(select(Zone).where(Zone.zone_code == code))
        if not zone:
            zone = Zone(
                zone_code=code,
                zone_name=name,
                department_id=dept_map[dept_name].id,
                description=desc,
                zone_type=ztype,
                zone_configuration=cfg,
            )
            db.add(zone)
            db.flush()
            created_counts["zones"] += 1
        zone_map[name] = zone

    camera_specs = [
        ("CAM-01", "Camera 01 — CNC Bay North", "Production", "Production Zone A", "placeholder", "unconnected://cam-01", "online"),
        ("CAM-02", "Camera 02 — Lathe Perimeter", "Production", "Production Zone A", "placeholder", "unconnected://cam-02", "online"),
        ("CAM-03", "Camera 03 — Press Machine Front", "Production", "Production Zone B", "placeholder", "unconnected://cam-03", "online"),
        ("CAM-04", "Camera 04 — Press Rear Conveyor", "Production", "Production Zone B", "placeholder", "unconnected://cam-04", "maintenance"),
        ("CAM-05", "Camera 05 — Welding Booth 1", "Welding", "Welding Zone A", "placeholder", "unconnected://cam-05", "online"),
        ("CAM-06", "Camera 06 — Welding Booth 2", "Welding", "Welding Zone A", "placeholder", "unconnected://cam-06", "offline"),
        ("CAM-07", "Camera 07 — Grinding Cell", "Welding", "Welding Zone B", "placeholder", "unconnected://cam-07", "online"),
        ("CAM-08", "Camera 08 — Sub-Assembly Line", "Assembly", "Assembly Zone A", "placeholder", "unconnected://cam-08", "online"),
        ("CAM-09", "Camera 09 — Packing Station", "Assembly", "Assembly Zone B", "placeholder", "unconnected://cam-09", "online"),
        ("CAM-10", "Camera 10 — Forklift Aisle 3", "Warehouse", "Storage Zone A", "placeholder", "unconnected://cam-10", "online"),
        ("CAM-11", "Camera 11 — Unloading Dock B", "Warehouse", "Storage Zone B", "placeholder", "unconnected://cam-11", "offline"),
    ]
    cam_map: dict[str, Camera] = {}
    for code, name, dept_name, zone_name, ctype, source, status in camera_specs:
        cam = db.scalar(select(Camera).where(Camera.camera_code == code))
        if not cam:
            cam = Camera(
                camera_code=code,
                camera_name=name,
                department_id=dept_map[dept_name].id,
                zone_id=zone_map[zone_name].id,
                camera_type=ctype,
                camera_source=source,
                status=status,
            )
            db.add(cam)
            db.flush()
            created_counts["cameras"] += 1
        cam_map[code] = cam

    task_specs = [
        ("Precision Lathe Operation", "CNC machining and dimensional checks.", "Production"),
        ("Hydraulic Press Operation", "Sheet metal stamping and press feed.", "Production"),
        ("Structural Frame Welding", "Arc welding of chassis assemblies.", "Welding"),
        ("Surface Grinding", "Weld seam grinding and finishing.", "Welding"),
        ("Sub-Assembly Inspection", "Component mounting and torque audit.", "Assembly"),
        ("Forklift Pallet Movement", "Rack staging and aisle transport.", "Warehouse"),
        ("Freight Unloading", "Inbound pallet verification at dock.", "Warehouse"),
    ]
    task_map: dict[str, Task] = {}
    for tname, desc, dept_name in task_specs:
        task = db.scalar(
            select(Task).where(Task.task_name == tname, Task.department_id == dept_map[dept_name].id)
        )
        if not task:
            task = Task(task_name=tname, description=desc, department_id=dept_map[dept_name].id, status="active")
            db.add(task)
            db.flush()
            created_counts["tasks"] += 1
        task_map[tname] = task

    ppe_zone_map = {
        "Production Zone A": ["Hard Hat", "Safety Vest", "Safety Goggles", "Ear Protection", "Steel-Toe Boots"],
        "Production Zone B": ["Hard Hat", "Safety Vest", "Safety Goggles", "Steel-Toe Boots"],
        "Welding Zone A": ["Hard Hat", "Safety Goggles", "Gloves", "Respirator", "Steel-Toe Boots"],
        "Welding Zone B": ["Hard Hat", "Safety Goggles", "Gloves", "Ear Protection"],
        "Assembly Zone A": ["Hard Hat", "Safety Vest", "Gloves", "Steel-Toe Boots"],
        "Assembly Zone B": ["Safety Vest", "Gloves", "Steel-Toe Boots"],
        "Storage Zone A": ["Hard Hat", "Safety Vest", "Steel-Toe Boots"],
        "Storage Zone B": ["Hard Hat", "Safety Vest", "Gloves", "Steel-Toe Boots"],
    }
    for zone_name, items in ppe_zone_map.items():
        zone_id = zone_map[zone_name].id
        for ppe_type in items:
            exists = db.scalar(
                select(PpeRequirement).where(
                    PpeRequirement.zone_id == zone_id,
                    PpeRequirement.task_id.is_(None),
                    PpeRequirement.ppe_type == ppe_type,
                )
            )
            if not exists:
                db.add(PpeRequirement(zone_id=zone_id, task_id=None, ppe_type=ppe_type, required=True))
                created_counts["ppe_requirements"] += 1

    worker_specs = [
        ("WRK-1042", "Arjun Nair", "Production", "Production Zone A", "Precision Lathe Operation", "QR-SG-1042", "verified"),
        ("WRK-1171", "Sneha Iyer", "Production", "Production Zone B", "Hydraulic Press Operation", "QR-SG-1171", "verified"),
        ("WRK-1129", "Meera Krishnan", "Welding", "Welding Zone A", "Structural Frame Welding", "QR-SG-1129", "verified"),
        ("WRK-1190", "Rohan Kulkarni", "Welding", "Welding Zone B", "Surface Grinding", "QR-SG-1190", "pending"),
        ("WRK-1088", "Priya Deshmukh", "Assembly", "Assembly Zone A", "Sub-Assembly Inspection", "QR-SG-1088", "verified"),
        ("WRK-1202", "Divya Menon", "Assembly", "Assembly Zone B", "Sub-Assembly Inspection", "QR-SG-1202", "expired"),
        ("WRK-1105", "Rahul Verma", "Warehouse", "Storage Zone A", "Forklift Pallet Movement", "QR-SG-1105", "verified"),
        ("WRK-1154", "Karthik Rao", "Warehouse", "Storage Zone B", "Freight Unloading", "QR-SG-1154", "pending"),
    ]
    worker_map: dict[str, Worker] = {}
    for wcode, name, dept_name, zone_name, task_name, qr_tok, vstatus in worker_specs:
        worker = db.scalar(select(Worker).where(Worker.worker_code == wcode))
        if not worker:
            worker = Worker(
                worker_code=wcode,
                name=name,
                department_id=dept_map[dept_name].id,
                zone_id=zone_map[zone_name].id,
                task_id=task_map[task_name].id,
                qr_token=qr_tok,
                verification_status=vstatus,
            )
            db.add(worker)
            db.flush()
            created_counts["workers"] += 1
        worker_map[wcode] = worker

    rule_specs = [
        ("Helmet (Hard Hat) Requirement", "missing_helmet", "critical", 10, True, {"category": "PPE", "description": "Mandate helmets in machining, welding, and warehouse zones."}),
        ("High-Visibility Safety Vest", "missing_vest", "warning", 5, True, {"category": "PPE", "description": "Require reflective vests in shared vehicle and floor lanes."}),
        ("Machine Proximity Boundaries", "machine_proximity", "critical", 15, True, {"category": "Proximity", "warning_threshold_m": 2.5, "critical_threshold_m": 1.2, "description": "Trigger alerts when workers cross warning or critical radii."}),
        ("Fire / Flame Detection", "fire_hazard", "emergency", 35, True, {"category": "Hazard", "description": "Escalate flame hazards immediately to Emergency severity."}),
        ("Smoke Plume Detection", "smoke_hazard", "emergency", 25, True, {"category": "Hazard", "description": "Flag early smoke signatures near presses and welding booths."}),
    ]
    for rname, vtype, sev, pts, enabled, cfg in rule_specs:
        rule = db.scalar(select(SafetyRule).where(SafetyRule.violation_type == vtype))
        if not rule:
            db.add(
                SafetyRule(
                    rule_name=rname,
                    violation_type=vtype,
                    severity=sev,
                    deduction_points=pts,
                    enabled=enabled,
                    configuration=cfg,
                )
            )
            created_counts["safety_rules"] += 1

    # Seed initial events only if table is empty (so re-running never duplicates)
    existing_events = db.scalar(select(SafetyEvent.id).limit(1))
    if existing_events is None:
        event_specs = [
            ("WRK-1171", "CAM-03", "Production", "Production Zone B", "smoke_hazard", "emergency", "Seed demo: smoke hazard flagged near hydraulic press #2.", "open"),
            ("WRK-1042", "CAM-02", "Production", "Production Zone A", "machine_proximity", "critical", "Seed demo: worker crossed 1.2 m critical lathe perimeter.", "acknowledged"),
            ("WRK-1129", "CAM-05", "Welding", "Welding Zone A", "missing_helmet", "critical", "Seed demo: missing hard hat in welding booth 1.", "open"),
            ("WRK-1105", "CAM-10", "Warehouse", "Storage Zone A", "missing_vest", "warning", "Seed demo: missing high-visibility safety vest in aisle 3.", "open"),
            ("WRK-1154", "CAM-11", "Warehouse", "Storage Zone B", "missing_helmet", "warning", "Seed demo: hard hat reminder during dock unloading.", "resolved"),
        ]
        for wcode, ccode, dname, zname, vtype, sev, desc, est in event_specs:
            ev = SafetyEvent(
                worker_id=worker_map[wcode].id,
                camera_id=cam_map[ccode].id,
                department_id=dept_map[dname].id,
                zone_id=zone_map[zname].id,
                violation_type=vtype,
                severity=sev,
                description=desc,
                status=est,
                source_type="seed_demo",
            )
            db.add(ev)
            db.flush()
            created_counts["safety_events"] += 1

            alert = Alert(
                event_id=ev.id,
                message=desc,
                alert_type=sev,
                acknowledged=(est != "open"),
            )
            db.add(alert)
            created_counts["alerts"] += 1

    db.commit()
    return created_counts


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        counts = seed_database(db)
        print("Seed completed (idempotent):", counts)
    finally:
        db.close()


if __name__ == "__main__":
    main()
