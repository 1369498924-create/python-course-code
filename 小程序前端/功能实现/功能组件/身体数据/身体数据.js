// 【模块职责】职责：健康档案里“身体数据”的独立模块：表单默认值、从档案回填、目标计算、校验与提交打包都收在这里。
// 上游：页面/健康档案/健康档案.js 只负责把事件转进来、把结果 setData 回去。
// 下游：不直接发请求，产出交给页面调 updateProfile 写档案；身材选项和目标选项的文案也在本模块统一维护。
/**
 * 身体数据（独立功能模块）
 * 只负责：身高/体重/年龄/性别/活动水平/饮食目标/控糖低盐/疾病/身材 的表单读写、
 * 每日营养目标与 BMR/TDEE 展示、保存前校验。页面只引用，不写实现。
 */
const util = require('../../工具.js');

const 默认表单 = () => ({
  nickname: '',
  height: '',
  weight: '',
  age: '',
  gender: 'male',
  activityLevel: 'light',
  goal: 'maintain',
  dietaryPreferences: '',
  allergies: '',
  dietStyle: [],
  conditions: [],
  bodyShape: '',
  targetShape: ''
});

const 活动选项 = [
  { value: 'sedentary', label: '久坐' },
  { value: 'light', label: '轻度' },
  { value: 'moderate', label: '中度' },
  { value: 'active', label: '高度' }
];

const 目标选项 = [
  { value: 'lose', label: '减脂' },
  { value: 'maintain', label: '维持' },
  { value: 'gain', label: '增肌' }
];

// 控糖 / 低盐（多选）
const 饮食限制选项 = [
  { value: '控糖', label: '控糖', desc: '少精制碳水、少甜食' },
  { value: '低盐', label: '低盐', desc: '钠每天 ≤ 1500mg' }
];

// 主流疾病（多选，推荐会据此硬过滤）
const 疾病选项 = [
  { value: '糖尿病', label: '糖尿病' },
  { value: '高血压', label: '高血压' },
  { value: '高血脂', label: '高血脂' },
  { value: '痛风', label: '痛风/高尿酸' },
  { value: '脂肪肝', label: '脂肪肝' },
  { value: '慢性胃炎', label: '慢性胃炎' }
];

// 身材形状（当前身材 / 目标身材都从这里选）
const 身材选项 = [
  { value: 'pear', label: '梨形' },
  { value: 'apple', label: '苹果形' },
  { value: 'hourglass', label: '沙漏形' },
  { value: 'rectangle', label: '矩形' },
  { value: 'inverted', label: '倒三角' }
];

const 目标身材选项 = [
  { value: 'slimmer', label: '更瘦一点' },
  { value: 'keep', label: '保持现状' },
  { value: 'stronger', label: '更结实' },
  { value: 'leaner', label: '更有线条' },
  { value: 'bulk', label: '更壮一些' }
];

// 多选标签统一转成数组，兼容后端偶尔返回字符串的情况
function 标签数组(v) {
  if (Array.isArray(v)) return v.slice();
  if (!v) return [];
  return String(v).split(/[,，]/).map(x => x.trim()).filter(Boolean);
}

// 后端档案 → 表单
function 从档案填充(profile) {
  const p = profile || {};
  return {
    nickname: p.nickname || '',
    height: p.height || '',
    weight: p.weight || '',
    age: p.age || '',
    gender: p.gender || 'male',
    activityLevel: p.activityLevel || 'light',
    goal: p.goal || 'maintain',
    dietaryPreferences: 标签数组(p.dietaryPreferences).join(','),
    allergies: 标签数组(p.allergies).join(','),
    dietStyle: 标签数组(p.dietStyle),
    conditions: 标签数组(p.conditions),
    bodyShape: p.bodyShape || '',
    targetShape: p.targetShape || ''
  };
}

// 表单 → 每日营养目标（三项没填就算不出来）
function 计算目标(表单) {
  if (!表单 || !表单.height || !表单.weight || !表单.age) return null;
  return util.calcNutritionTargets(
    Number(表单.weight), Number(表单.height), Number(表单.age),
    表单.gender, 表单.activityLevel, 表单.goal
  );
}

// 保存前的校验，返回提示语；空字符串表示可以保存
function 校验(表单) {
  if (!表单.height || !表单.weight || !表单.age) return '先填身高、体重、年龄';
  if (Number(表单.height) < 100 || Number(表单.height) > 250) return '身高填 100~250cm';
  if (Number(表单.weight) < 25 || Number(表单.weight) > 200) return '体重填 25~200kg';
  if (Number(表单.age) < 10 || Number(表单.age) > 100) return '年龄填 10~100 岁';
  return '';
}

// 表单 → 后端 PUT /api/profile 的请求体
function 打包提交(表单) {
  const 拆标签 = s => (s || '').split(/[,，]/).map(x => x.trim()).filter(Boolean);
  return {
    nickname: 表单.nickname,
    height: Number(表单.height),
    weight: Number(表单.weight),
    age: Number(表单.age),
    gender: 表单.gender,
    activityLevel: 表单.activityLevel,
    goal: 表单.goal,
    dietaryPreferences: 拆标签(表单.dietaryPreferences),
    allergies: 拆标签(表单.allergies),
    dietStyle: 表单.dietStyle || [],
    conditions: 表单.conditions || [],
    bodyShape: 表单.bodyShape || '',
    targetShape: 表单.targetShape || ''
  };
}

// 重新算一次目标并写回页面
function 刷新目标(页面, 表单) {
  页面.setData({ body: { ...表单 }, goal: 计算目标(表单) });
}

// 输入框（data-field 指明改哪个字段）
function 输入(页面, e) {
  const field = e.currentTarget.dataset.field;
  刷新目标(页面, { ...页面.data.body, [field]: e.detail.value });
}

// 单选按钮（data-val）
function 选择(页面, e, field) {
  刷新目标(页面, { ...页面.data.body, [field]: e.currentTarget.dataset.val });
}

// 多选按钮（data-val）：点一下选中，再点取消
function 切换(页面, e, field) {
  const val = e.currentTarget.dataset.val;
  if (!val) return;
  const 原 = 标签数组(页面.data.body[field]);
  const idx = 原.indexOf(val);
  if (idx >= 0) 原.splice(idx, 1);
  else 原.push(val);
  页面.setData({ body: { ...页面.data.body, [field]: 原 } });
}

// 当前/目标身材的文字（页面展示用）
function 文字(选项, value) {
  const hit = (选项 || []).find(o => o.value === value);
  return hit ? hit.label : '';
}

module.exports = {
  默认表单,
  活动选项,
  目标选项,
  饮食限制选项,
  疾病选项,
  身材选项,
  目标身材选项,
  从档案填充,
  计算目标,
  校验,
  打包提交,
  刷新目标,
  输入,
  选择,
  切换,
  文字
};
