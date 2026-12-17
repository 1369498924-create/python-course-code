// 【模块职责】职责：运动消耗页，看今天吃多少、练多少、净摄入，按 MET 公式给出“要把盈余消耗掉需要做多少”的方案，并可记录/删除运动。
// 上游：首页“运动”快捷入口、健康档案的运动卡片。
// 下游：getExerciseOverview（总览与方案）、saveExerciseSettings（体重等参数）、addExerciseLog / deleteExerciseLog（运动记录表）。
const api = require('../../接口/接口请求.js');

Page({
  data: {
    isLoading: true,

    intakeText: '0',
    targetText: '0',
    burnedText: '0',
    netText: '0',
    statusText: '',
    statusTip: '',
    statusType: 'ok',

    groups: [],            // 运动方案：有氧 / 自重 / 负重
    settingGroups: [],     // 参数区：按分组渲染
    savingSettings: false,

    logList: [],
    totalBurnedText: '0'
  },

  // 每次进页面重新拉运动总览（吃多少、练多少、净摄入）。
  onShow() {
    this.loadData();
  },

  // 下拉刷新总览，拉完收起刷新动画。
  onPullDownRefresh() {
    this.loadData().then(() => wx.stopPullDownRefresh());
  },

  // 请求运动总览并交给 applyOverview 渲染。
  loadData() {
    this.setData({ isLoading: true });
    return api.getExerciseOverview().then(res => {
      this.applyOverview(res.data || res);
    }).catch(() => {
      this.setData({ isLoading: false });
    });
  },

  // 渲染总览：先按盈余分成三种状态文案（超出目标 / 还有额度 / 刚好达标），再把运动方案、参数分组、最近记录都补上展示字段。
  // 方法：三态文案：按净摄入与目标的差分成“超出/还有额度/刚好达标”，再给每种运动补展示字段。
  applyOverview(d) {
    if (!d) {
      this.setData({ isLoading: false });
      return;
    }

    let statusText = '', statusTip = '', statusType = 'ok';
    if (d.surplus > 0) {
      statusType = 'over';
      statusText = `超出目标 ${d.surplus} 千卡`;
      statusTip = '下面任意一种运动都能把超出的部分消耗掉，选你方便的';
    } else if (d.remaining > 0) {
      statusType = 'spare';
      statusText = `还有 ${d.remaining} 千卡额度`;
      statusTip = '今天还没吃够，运动的话可以提前留出额度';
    } else {
      statusText = '刚好达标';
      statusTip = '摄入和目标持平，保持住';
    }

    const surplus = Number(d.surplus) || 0;

    const groups = (d.groups || []).map(g => ({
      name: g.name,
      plans: (g.plans || []).map(p => this.decoratePlan(p, surplus))
    }));

    const settingGroups = (d.settingGroups || []).map(g => ({
      name: g.name,
      fields: (g.fields || []).map(f => ({
        ...f,
        valueText: String(f.value)
      }))
    }));

    const logs = (d.logs || []).map(l => ({
      id: l.id,
      typeName: l.typeName,
      detail: l.detail,
      caloriesText: l.caloriesText
    }));

    this.setData({
      isLoading: false,
      intakeText: String(d.intake),
      targetText: String(d.calorieTarget),
      burnedText: String(d.burned),
      netText: String(d.netCalories),
      totalBurnedText: String(d.burned),
      statusText, statusTip, statusType,
      groups,
      settingGroups,
      logList: logs
    });
  },

  // 给单个运动方案算展示文案：按模式（按时长 / 按个数 / 按组）算出需要做多少、大约多久，量大时提示分多次或多天；输入框默认值做限幅，避免把“2050 个”直接填进去。
  // 方法：模式换算：按时长、按个数、按组三种口径把“要消耗多少”换成“要做多少”，量太大时提示分多次或多天。
  decoratePlan(p, surplus) {
    const needed = Number(p.unitsNeeded) || 0;
    const perUnit = Number(p.kcalPerUnit) || 0;
    const session = Number(p.sessionKcal) || 0;
    const defaultAmount = Number(p.defaultAmount) || 20;
    const minutesNeeded = Number(p.minutesNeeded) || 0;

    const unitLabel = p.mode === 'time' ? '分钟' : (p.mode === 'reps' ? '个' : '组');
    const perText = `${perUnit} 千卡/${unitLabel}`;

    let resultText;
    if (surplus > 0 && needed > 0) {
      if (p.mode === 'reps') {
        resultText = `需要 ${needed} 个，约 ${minutesNeeded} 分钟`;
        if (needed > 200) resultText += '，建议分多次做';
      } else if (p.mode === 'time') {
        resultText = `需要 ${needed} 分钟`;
        if (needed > 180) resultText += `（约 ${Math.round(needed / 60 * 10) / 10} 小时），建议分多次`;
      } else {
        resultText = `需要 ${needed} 组`;
        if (needed > 30) resultText += '，建议分多天或换有氧';
      }
    } else {
      resultText = `${defaultAmount} ${unitLabel}约消耗 ${session} 千卡`;
    }

    // 输入框默认值限幅，避免把“2050 个”直接填进去
    let inputDefault = needed > 0 ? needed : defaultAmount;
    if (p.mode === 'time' && inputDefault > 120) inputDefault = 30;
    if (p.mode === 'reps' && inputDefault > 100) inputDefault = 30;
    if (p.mode === 'weights' && inputDefault > 20) inputDefault = 5;

    return {
      key: p.key,
      name: p.name,
      icon: p.icon,
      badge: p.badge || '',
      mode: p.mode,
      unitLabel,
      perText,
      resultText,
      inputValue: String(inputDefault)
    };
  },

  /* ---------- 参数编辑（动态字段） ---------- */
  // 参数区动态字段输入：按分组下标和字段下标定位后更新。
  onSettingInput(e) {
    const gi = Number(e.currentTarget.dataset.gi);
    const fi = Number(e.currentTarget.dataset.fi);
    const value = e.detail.value;

    const settingGroups = this.data.settingGroups.map((g, i) => {
      if (i !== gi) return g;
      return {
        name: g.name,
        fields: g.fields.map((f, j) => j === fi ? { ...f, valueText: value } : f)
      };
    });
    this.setData({ settingGroups });
  },

  // 保存运动参数：把所有强度字段收集起来，空值或非正数保留原值，越界自动夹到上下限并提示，保存成功后直接用返回的总览刷新页面。
  saveSettings() {
    // 把页面上的所有强度字段收集起来
    const payload = {};
    this.data.settingGroups.forEach(g => {
      g.fields.forEach(f => {
        const n = Number(f.valueText);
        if (!isFinite(n) || n <= 0) {
          payload[f.field] = f.value;
        } else if (n < f.min || n > f.max) {
          payload[f.field] = Math.min(Math.max(n, f.min), f.max);
          wx.showToast({ title: `${f.label}已调整到 ${payload[f.field]}`, icon: 'none' });
        } else {
          payload[f.field] = n;
        }
      });
    });

    this.setData({ savingSettings: true });
    api.saveExerciseSettings(payload).then(res => {
      wx.showToast({ title: '参数已保存', icon: 'success' });
      this.applyOverview(res.data || res);
      this.setData({ savingSettings: false });
    }).catch(() => {
      this.setData({ savingSettings: false });
      wx.showToast({ title: '保存失败', icon: 'none' });
    });
  },

  /* ---------- 记录运动 ---------- */
  // 修改某个运动方案要做的量。
  onAmountInput(e) {
    const key = e.currentTarget.dataset.key;
    const value = e.detail.value;
    const groups = this.data.groups.map(g => ({
      name: g.name,
      plans: g.plans.map(p => p.key === key ? { ...p, inputValue: value } : p)
    }));
    this.setData({ groups });
  },

  // 记录一次运动：量为 0 直接拦下，成功用返回的总览刷新（今日消耗和净摄入会变）。
  record(e) {
    const key = e.currentTarget.dataset.key;
    let amount = 0;
    this.data.groups.forEach(g => {
      g.plans.forEach(p => {
        if (p.key === key) amount = Number(p.inputValue) || 0;
      });
    });

    if (amount <= 0) {
      wx.showToast({ title: '请填写做的量', icon: 'none' });
      return;
    }

    api.addExerciseLog({ type: key, amount }).then(res => {
      wx.showToast({ title: res.message || '已记录', icon: 'none' });
      this.applyOverview(res.data || res);
    }).catch(err => {
      wx.showToast({ title: (err && err.data && err.data.message) || '记录失败', icon: 'none' });
    });
  },

  // 删除一条运动记录：确认后调接口，删除后今日消耗相应减少。
  deleteLog(e) {
    const id = e.currentTarget.dataset.id;
    wx.showModal({
      title: '删除这条运动记录？',
      content: '删除后今日消耗会相应减少',
      success: (r) => {
        if (!r.confirm) return;
        api.deleteExerciseLog(id).then(res => {
          this.applyOverview(res.data || res);
          wx.showToast({ title: '已删除', icon: 'none' });
        }).catch(() => {
          wx.showToast({ title: '删除失败', icon: 'none' });
        });
      }
    });
  }
});
