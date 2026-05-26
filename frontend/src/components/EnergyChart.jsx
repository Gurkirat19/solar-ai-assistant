import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer
} from "recharts";

const data = [
  { month: "Jan", energy: 120 },
  { month: "Feb", energy: 180 },
  { month: "Mar", energy: 250 },
  { month: "Apr", energy: 320 },
  { month: "May", energy: 400 },
];

function EnergyChart() {

  return (

    <div className="chart-container">

      <h2>Energy Production</h2>

      <ResponsiveContainer
        width="100%"
        height={300}
      >

        <LineChart data={data}>

          <XAxis dataKey="month" />

          <YAxis />

          <Tooltip />

          <Line
            type="monotone"
            dataKey="energy"
          />

        </LineChart>

      </ResponsiveContainer>

    </div>
  );
}

export default EnergyChart;