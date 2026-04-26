"""
结果数据契约（冻结版 - 2026-04-26）。

阶段3（选型与校核）、阶段4（人工覆盖）、阶段5（报告体系）并行开发前，
必须共同遵守此契约。修改此文件需要三方确认。

================================================================
1. Design Node Result（末端回路 / 馈线 / 备用）
   适用：Circuit、Feeder、Spare
================================================================

每个出线节点的标准结果结构：

{
  // --- 基础标识 ---
  "node_id": "C1",              // 节点 ID
  "node_type": "circuit",        // circuit / feeder / spare

  // --- 设计输入（设计师填写，不改） ---
  "design_load_kw": 5.0,        // 设计容量（circuit: design_load_kw, feeder: design_capacity_kw）
  "demand_factor": 0.8,        // 需用系数（仅 circuit）
  "power_factor": 0.9,          // 功率因数（仅 circuit）

  // --- 负荷汇总结果（阶段2 load_aggregator 输出） ---
  "downstream_load_kw": 0.0,     // 下级配电箱汇总负荷（仅 feeder）
  "declared_capacity_kw": 0.0,    // 声明容量 = design_capacity_kw（仅 feeder）
  "adopted_load_kw": 4.0,       // 最终采用容量（根据 capacity_mode 计算）

  // --- 自动选型结果（阶段3 device_selector 输出） ---
  "auto_breaker": {                // 自动选型断路器
    "model": "NSX100N/63A",
    "In": 63.0,                  // 额定电流 (A)
    "Icu": 25.0,                 // 极限短路分断能力 (kA)
    "Iop": 630.0,                // 瞬时脱扣整定值 (A)
    "selection_reason": "按 Ic=12.3A, 选 In>=16A, 校验通过"
  },
  "auto_cable": {                  // 自动选型电缆
    "model": "YJV-5x16",
    "section_mm2": 16.0,
    "selection_reason": "按 In=63A, 载流量校验通过, 压降 2.1% < 3%"
  },

  // --- 人工覆盖（阶段4 parameter_overrides 输出） ---
  "manual_override": {              // 人工覆盖（未覆盖则为 null）
    "breaker_model": "NSX100N/80A",  // 覆盖后的断路器
    "cable": "YJV-5x25",            // 覆盖后的电缆
    "override_source": "parameter_overrides/overrides_AP-1.json"
  },

  // --- 最终结果（auto 与 manual 合并） ---
  "final_breaker": {
    "model": "NSX100N/80A",    // 优先使用 manual，否则 auto
    "In": 80.0,
    "Icu": 25.0,
    "Iop": 800.0
  },
  "final_cable": {
    "model": "YJV-5x25",
    "section_mm2": 25.0
  },
  "calculated_current_a": 12.3,    // 计算电流 (A) = adopted_load_kw * 1000 / (√3 * U * cosφ)

  // --- 工程校核（阶段3 engineering_checker 输出） ---
  "checks": [
    {
      "check_id": "breaker_Ic",
      "description": "断路器额定电流 >= 计算电流",
      "requirement": "In >= Ic",
      "actual": "In=80A >= Ic=12.3A",
      "passed": true
    },
    {
      "check_id": "breaker_Icu",
      "description": "断路器分断能力 >= 短路电流",
      "requirement": "Icu >= Ik",
      "actual": "Icu=25kA >= Ik=18.5kA",
      "passed": true
    },
    {
      "check_id": "cable_ampacity",
      "description": "电缆载流量 >= 断路器额定电流",
      "requirement": "Iz >= In",
      "actual": "Iz=105A >= In=80A",
      "passed": true
    },
    {
      "check_id": "voltage_drop",
      "description": "电压降 < 允许值",
      "requirement": "ΔU% < 3%",
      "actual": "ΔU=2.1% < 3%",
      "passed": true
    }
  ],
  "check_summary": {
    "all_passed": true,
    "error_count": 0,
    "warning_count": 0
  }
}

================================================================
2. Panel Result（配电箱）
================================================================

{
  "panel_id": "AP-1",
  "system_id": "DEFAULT",          // 所属配电系统
  "total_load_kw": 37.5,            // 总负荷（sum of children.adopted_load_kw）
  "incomer_current_a": 56.8,      // 进线计算电流 (A)

  // --- 进线自动选型 ---
  "auto_incomer_breaker": {
    "model": "MT16H1",
    "In": 160.0,
    "Icu": 35.0,
    "Iop": 1600.0
  },
  "auto_incomer_cable": {
    "model": "YJV-4x95",
    "section_mm2": 95.0
  },

  // --- 进线人工覆盖 ---
  "manual_incomer_override": {
    "breaker_model": null,           // 未覆盖则为 null
    "cable": null
  },

  // --- 进线最终结果 ---
  "final_incomer_breaker": {
    "model": "MT16H1",
    "In": 160.0,
    "Icu": 35.0,
    "Iop": 1600.0
  },
  "final_incomer_cable": {
    "model": "YJV-4x95",
    "section_mm2": 95.0
  },

  // --- 子节点结果（同 Design Node Result 结构） ---
  "children": [
    // ... Design Node Result 列表
  ],

  // --- Panel 级校核 ---
  "checks": [
    {
      "check_id": "selectivity",
      "description": "上下级断路器选择性配合",
      "requirement": "上级 Iop > 下级 Icu",
      "actual": "上级 Iop=1600A > 下级 Icu=25kA",
      "passed": true,
      "level": 1  // 选择性级别
    }
  ],
  "check_summary": {
    "all_passed": true,
    "error_count": 0,
    "warning_count": 0
  }
}

================================================================
3. Project Report（整个项目）
================================================================

{
  "version": "2.0",
  "project_name": "示例办公楼电气系统",
  "generated_at": "2026-04-26T10:30:00",

  // --- 项目拓扑 ---
  "roots": ["AP-1", "AP-AC"],     // 所有根节点（多棵树的森林）
  "distribution_systems": [            // 配电系统列表（预留，当前默认 DEFAULT）
    {
      "id": "DEFAULT",
      "name": "普通照明插座系统",
      "root_panels": ["AP-1"]
    }
  ],

  // --- 系统级结果 ---
  "systems": [                       // 按 bottom_up 顺序
    {
      "panel_id": "AL-1",
      "system_id": "DEFAULT",
      "status": "success",           // success / failed / skipped
      "total_load_kw": 22.3,
      "incomer_current_a": 37.65,
      "final_incomer_breaker": "C50",
      "final_incomer_cable": "YJV-5×50",
      "output_file": "AL-1.dxf",
      "children": [
        // ... Design Node Result（简化版，仅关键字段）
        {
          "node_id": "C1",
          "node_type": "circuit",
          "adopted_load_kw": 4.0,
          "final_breaker": "C10",
          "final_cable": "YJV-3x2.5",
          "checks_summary": {"all_passed": true}
        }
      ]
    },
    {
      "panel_id": "AP-1",
      "system_id": "DEFAULT",
      "status": "success",
      "total_load_kw": 37.5,
      "incomer_current_a": 56.8,
      "final_incomer_breaker": "MT16H1",
      "final_incomer_cable": "YJV-4x95",
      "output_file": "AP-1.dxf",
      "children": [
        {
          "node_id": "F-AL-1",
          "node_type": "feeder",
          "adopted_load_kw": 22.3,
          "downstream_load_kw": 22.3,
          "declared_capacity_kw": 30.0,
          "capacity_mode": "max",
          "final_breaker": "NSX100N/63A",
          "final_cable": "YJV-5x16",
          "checks_summary": {"all_passed": true}
        }
      ]
    }
  ],

  // --- 项目级问题列表 ---
  "issues": [                         // 所有 warning/error 汇总
    {
      "level": "error",              // error / warning / info
      "source": "ProjectValidator",
      "panel_id": null,               // 若为 null 表示项目级
      "node_id": null,
      "message": "检测到循环供电"
    },
    {
      "level": "warning",
      "source": "engineering_checker",
      "panel_id": "AP-1",
      "node_id": "F-AL-1",
      "check_id": "voltage_drop",
      "message": "电压降 3.2% 略超 3%，建议增大截面"
    }
  ],

  "summary": {
    "total_systems": 3,
    "success_count": 3,
    "failed_count": 0,
    "error_count": 0,
    "warning_count": 1
  },

  // --- 所需 CAD 块清单 ---
  "required_blocks": ["panel_AP-1", "circuit_C1", "feeder_F-AL-1"]
}

================================================================
字段映射说明（现有代码 → 新契约）
================================================================

现有字段                         新契约字段
------------------------------------------------------------
circuit.adopted_load_kw           → Design Node Result.adopted_load_kw
circuit.breaker_model (auto)      → auto_breaker.model
circuit.breaker_In                → auto_breaker.In
circuit.cable (auto)               → auto_cable.model
panel.total_load                  → Panel Result.total_load_kw
panel.calculated["incomer_breaker"] → auto_incomer_breaker.model
panel.calculated["incomer_cable"]   → auto_incomer_cable.model
orchestrator.report["generated_systems"] → Project Report.systems（升级版）
