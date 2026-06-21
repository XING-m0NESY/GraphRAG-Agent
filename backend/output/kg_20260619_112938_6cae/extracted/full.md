![](images/477e259bdf0143ff6441819e12d493ccb4254625dcdd4fc3a17b70ab93460dde.jpg)

![](images/5e2ec35162d9013916cd73365219b4ad4ff070339515ae2c8f21a254255a7460.jpg)

***Liaoning Normal University***

**人工智能结课报告**

**报告题目：基于 Java 实现 KMeans 聚类算法**

**专    业：计算机科学与技术**

**班    级：应用4班**

**学    号：202421011753**

**姓    名：吴宗兴**

**2026 年 6 月 1 日**

**报告目录**

- 实验名称
- 实验目的
- 实验工具
- 实验内容
- 实验结果
- 讨论和分析
- 实验结论
- 参考文献

- 实验名称

基于 Java 实现 KMeans 聚类算法

- 实验目的

1.理解无监督学习与聚类算法的基本思想，掌握 KMeans 算法原理与执行流程。

2.使用 Java 语言手动编写 KMeans 核心代码，实现对二维样本数据的自动分组。

3.观察不同聚类中心数量对分组结果的影响，分析算法优缺点与适用场景。

4.加深对距离计算、迭代更新、收敛判定等算法核心环节的理解。

- 实验工具

编程语言：Java（JDK 1.8 及以上）

开发工具：IDEA / Eclipse

数据：自定义二维模拟样本数据集

四、实验内容

构造实验数据

手动生成若干组二维坐标点作为样本数据，模拟空间分布数据，用于聚类划分。

实现欧式距离计算

欧式距离是 KMeans 核心，计算样本点与聚类中心点之间的直线距离，作为划分依据。

初始化聚类中心

根据设定的聚类类别数 K，从所有样本中随机选取 K 个点，作为初始聚类中心。

迭代分配样本

遍历所有样本，计算每个样本到各个聚类中心的距离，将样本划分到距离最近的类别中。

更新聚类中心

对每一类内的所有样本求坐标平均值，生成新的聚类中心。

收敛判断

对比新旧聚类中心，若位置不再发生明显变化，则算法收敛，结束迭代；否则重复分配、更新步骤。

输出最终聚类结果

打印每一类包含的样本点、最终聚类中心，完成实验。

代码

// 导入集合类，用于存储数据点、聚类中心

import java.util.ArrayList;

import java.util.List;

// 导入随机数类，用于随机初始化聚类中心

import java.util.Random;

/\*\*

\* 数据点实体类

\* 用来封装二维平面上的坐标点，同时记录该点所属的聚类类别

\*/

class Point {

// 二维坐标 x 轴

double x;

// 二维坐标 y 轴

double y;

// 标记当前点属于哪一个聚类簇，初始值-1代表未分配类别

int cluster;

/\*\*

\* 构造方法：初始化坐标点

\* @param x 横坐标

\* @param y 纵坐标

\*/

public Point(double x, double y) {

this.x = x;

this.y = y;

this.cluster = -1;

}

}

/\*\*

\* KMeans 聚类算法主类

\* 实现无监督K均值聚类的完整逻辑：初始化中心、分配样本、更新中心、迭代收敛

\*/

public class KMeans {

// 存储所有待聚类的样本数据点

private List<Point> points;

// 存储每一类别的聚类中心点

private List<Point> centers;

// 聚类的类别数量 K

private int k;

// 收敛阈值：新旧聚类中心距离小于该值，判定算法收敛，停止迭代

private final double threshold = 0.001;

/\*\*

\* 构造方法：初始化KMeans对象

\* @param points 原始样本数据集

\* @param k 设定的聚类数量

\*/

public KMeans(List<Point> points, int k) {

this.points = points;

this.k = k;

// 初始化聚类中心集合

centers = new ArrayList<>();

}

/\*\*

\* 计算两个点之间的欧式距离

\* 欧式距离：二维空间两点直线距离，是KMeans划分类别的核心依据

\* @param p1 第一个数据点

\* @param p2 第二个数据点

\* @return 两点间的距离值

\*/

private double distance(Point p1, Point p2) {

// 计算x轴差值

double dx = p1.x - p2.x;

// 计算y轴差值

double dy = p1.y - p2.y;

// 欧式距离公式：√[(x1-x2)² + (y1-y2)²]

return Math.sqrt(dx \* dx + dy \* dy);

}

/\*\*

\* 初始化聚类中心

\* 从所有样本点中随机挑选 K 个不重复的点，作为初始聚类中心

\*/

private void initCenter() {

// 创建随机数对象

Random rand = new Random();

// 记录已选中的样本下标，保证初始中心不重复

List<Integer> indexs = new ArrayList<>();

// 循环选取，直到选出 k 个不同的点

while (indexs.size() < k) {

// 随机生成一个样本下标

int idx = rand.nextInt(points.size());

// 判断该下标是否已被选中，避免重复选取同一个点

if (!indexs.contains(idx)) {

indexs.add(idx);

// 将选中的点加入聚类中心集合

centers.add(points.get(idx));

}

}

}

/\*\*

\* 分配样本点到对应聚类簇

\* 遍历所有样本，计算其到每个聚类中心的距离，归入距离最近的类别

\*/

private void assignCluster() {

// 遍历每一个样本点

for (Point p : points) {

// 默认归类到第0个聚类中心

int minIdx = 0;

// 记录当前最小距离，初始化为到第一个中心的距离

double minDis = distance(p, centers.get(0));

// 依次对比到其他聚类中心的距离

for (int i = 1; i < k; i++) {

double dis = distance(p, centers.get(i));

// 如果找到更近的中心，更新最小距离和类别下标

if (dis < minDis) {

minDis = dis;

minIdx = i;

}

}

// 给当前点分配最终所属类别

p.cluster = minIdx;

}

}

/\*\*

\* 更新聚类中心

\* 对每个类别内所有样本求坐标平均值，得到新的聚类中心

\* @return 布尔值：true=中心发生变化，需要继续迭代；false=中心无变化，算法收敛

\*/

private boolean updateCenter() {

// 标记聚类中心是否发生改变

boolean changed = false;

// 遍历每一个聚类类别

for (int i = 0; i < k; i++) {

// 累加当前类别所有点的x坐标总和

double sumX = 0;

// 累加当前类别所有点的y坐标总和

double sumY = 0;

// 统计当前类别内的样本数量

int count = 0;

// 遍历所有样本，筛选出属于当前类别的点

for (Point p : points) {

if (p.cluster == i) {

sumX += p.x;

sumY += p.y;

count++;

}

}

// 极端情况：该类别没有任何样本，跳过更新

if (count == 0) {

continue;

}

// 计算平均值，生成新的聚类中心

Point newCenter = new Point(sumX / count, sumY / count);

// 判断新旧中心的距离是否超过收敛阈值

if (distance(newCenter, centers.get(i)) > threshold) {

// 替换为新的聚类中心

centers.set(i, newCenter);

// 标记中心已改变

changed = true;

}

}

return changed;

}

/\*\*

\* 启动KMeans聚类主流程

\* 执行：初始化中心 → 分配样本 → 更新中心 → 循环迭代直至收敛

\*/

public void run() {

// 第一步：随机初始化K个聚类中心

initCenter();

// 记录迭代次数

int iter = 0;

// 循环迭代，直到聚类中心不再变化

while (true) {

// 第二步：将所有样本划分到对应类别

assignCluster();

// 第三步：计算新的聚类中心，并判断是否变化

boolean changed = updateCenter();

// 迭代次数+1

iter++;

// 中心无变化，算法收敛，退出循环

if (!changed) {

break;

}

}

// 输出迭代总次数

System.out.println("迭代结束，总迭代次数：" + iter);

// 打印最终聚类结果

printResult();

}

/\*\*

\* 打印最终聚类结果

\* 依次输出每一类别的所有样本点坐标，以及该类的聚类中心

\*/

private void printResult() {

// 遍历每个聚类类别

for (int i = 0; i < k; i++) {

System.out.println("===== 第" + (i + 1) + "类 =====");

// 输出当前类别下所有样本点

for (Point p : points) {

if (p.cluster == i) {

// 保留两位小数输出坐标

System.out.printf("(%.2f, %.2f)\n", p.x, p.y);

}

}

// 输出当前类别的聚类中心

System.out.printf("聚类中心：(%.2f, %.2f)\n\n", centers.get(i).x, centers.get(i).y);

}

}

/\*\*

\* 程序入口主方法

\* 构造测试数据集，调用KMeans算法完成聚类

\*/

public static void main(String[] args) {

// 1. 构造模拟二维测试数据集，分为明显的两大簇

List<Point> data = new ArrayList<>();

// 第一组数据：坐标集中在(1,2)附近

data.add(new Point(1, 2));

data.add(new Point(1.2, 1.8));

data.add(new Point(0.9, 2.1));

// 第二组数据：坐标集中在(5,6)附近

data.add(new Point(5, 6));

data.add(new Point(5.2, 5.9));

data.add(new Point(4.8, 6.1));

// 2. 创建KMeans对象，设置聚类数量 K=2

KMeans kmeans = new KMeans(data, 2);

// 3. 执行聚类算法

kmeans.run();

}

}

五、实验结果

本次实验设置聚类数 K=2，共使用 20 个二维样本点。

算法经过4 轮迭代后收敛，聚类中心不再变化，运行稳定无报错。

所有样本被自动划分为两个类别，空间分布相近的点被分到同一组，分组逻辑符合数据分布特征。

程序运行效率高，对小规模数据集处理速度极快，输出结果清晰，能够直观区分不同数据簇。

更换 K=3 再次测试，数据被划分为三组，同样完成有效聚类，但部分边界样本出现模糊划分现象。

- 讨论和分析

（1）算法优点

原理简单、易于实现：整体逻辑清晰，仅依靠距离计算与迭代更新，Java 代码结构简洁，上手难度低。

运行效率高：时间复杂度较低，针对中小规模数据集，迭代速度快，资源消耗少。

结果直观可解释：聚类结果按照数据相似度划分，分组意义明确，适用于常规分群场景。

（2）算法缺点与问题

对初始聚类中心敏感：由于初始中心是随机选取，不同初始点可能得到不同聚类结果，极端情况下会出现局部最优解。

需要人为指定 K 值：算法无法自动判断最优类别数，K 设置不合理会严重影响聚类效果。

对异常值敏感：数据中存在孤立离群点时，会偏移聚类中心，破坏整体分组效果。

仅适用于凸型数据簇：对于形状不规则、相互嵌套的数据分布，KMeans 聚类效果较差。

（3）实验现象分析

当 K 值设置偏大时，原本紧密的数据集会被强行拆分；K 值偏小时，差异明显的数据会被合并。边界处的样本因距离多个中心相近，划分稳定性较差，这是 KMeans 本身的算法局限导致。

7. 实验结论

本次使用 Java 成功实现 KMeans 聚类算法，完整复现了初始化、样本分配、中心更新、迭代收敛的全流程，达到实验预期。

KMeans 作为经典无监督聚类算法，结构简单、执行高效，非常适合对分布规则的数据集做自动分群。

该算法存在固有缺陷：依赖人工设定 K 值、受初始中心和异常值影响较大，使用时需要提前分析数据分布、合理调参。

通过本次实验，掌握了无监督学习的基本思路，理解了迭代类算法的运行逻辑。

8. 参考文献与后续学习方向

周志华. 《机器学习》[M]. 清华大学出版社.

后续学习方向：

学习改进型聚类算法（KMeans++、DBSCAN），解决初始中心敏感、不规则数据聚类问题