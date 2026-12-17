// 【模块职责】职责：跨页面复用的通用小工具（今天的日期字符串等），避免各页面各写一份。
// 上游：拍照识别、营养首页等页面 require 使用。
// 下游：纯前端函数，不调接口。
// 日期格式化
function formatDate(date) {
  const d = new Date(date);
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

// 今天日期
function todayStr() {
  return formatDate(new Date());
}

// 获取最近 n 天日期数组
function getRecentDays(n) {
  const days = [];
  for (let i = n - 1; i >= 0; i--) {
    const d = new Date();
    d.setDate(d.getDate() - i);
    days.push(formatDate(d));
  }
  return days;
}

// 计算 BMR（Mifflin-St Jeor 公式）
function calcBMR(weight, height, age, gender) {
  let bmr = 10 * weight + 6.25 * height - 5 * age;
  if (gender === 'male') bmr += 5;
  else bmr -= 161;
  return Math.round(bmr);
}

// 根据活动系数和目标计算每日营养目标
function calcNutritionTargets(weight, height, age, gender, activityLevel, goal) {
  const bmr = calcBMR(weight, height, age, gender);
  const activityMap = {
    'sedentary': 1.2,      // 久坐
    'light': 1.375,         // 轻度活动
    'moderate': 1.55,       // 中度活动
    'active': 1.725         // 高度活动
  };
  const goalMap = {
    'lose': 0.85,           // 减脂
    'maintain': 1.0,        // 维持
    'gain': 1.1             // 增肌
  };
  const tdee = bmr * (activityMap[activityLevel] || 1.2) * (goalMap[goal] || 1.0);
  const calories = Math.round(tdee);
  const protein = Math.round((calories * 0.25) / 4);  // 25% 热量来自蛋白质
  const carbs = Math.round((calories * 0.5) / 4);      // 50% 热量来自碳水
  const fat = Math.round((calories * 0.25) / 9);       // 25% 热量来自脂肪
  return { calories, protein, carbs, fat };
}

// 餐次中文映射
const MEAL_TYPE_LABELS = {
  breakfast: '早餐',
  lunch: '午餐',
  dinner: '晚餐',
  snack: '加餐'
};

// 目标中文映射
const GOAL_LABELS = {
  lose: '减脂',
  maintain: '维持',
  gain: '增肌'
};

// 活动系数中文映射
const ACTIVITY_LABELS = {
  sedentary: '久坐不动',
  light: '轻度活动',
  moderate: '中度活动',
  active: '高度活动'
};

module.exports = {
  formatDate,
  todayStr,
  getRecentDays,
  calcBMR,
  calcNutritionTargets,
  MEAL_TYPE_LABELS,
  GOAL_LABELS,
  ACTIVITY_LABELS
};
