import {
  FaUser
} from "react-icons/fa";

function Sidebar(){

  return(

    <div className="
    w-[260px]
    min-h-screen
    bg-white/5
    backdrop-blur-xl
    border-r
    border-white/10
    p-8
    fixed
    left-0
    top-0">

      <h1 className="
      text-3xl
      font-black
      mb-12
      bg-gradient-to-r
      from-cyan-400
      to-green-400
      text-transparent
      bg-clip-text">
        Solar AI
      </h1>

      <div className="space-y-6 text-gray-300">

        <div className="flex gap-4 items-center">
          <FaChartLine /> Dashboard
        </div>

        <div className="flex gap-4 items-center">
          <FaCloudSun /> Weather
        </div>

        <div className="flex gap-4 items-center">
          <FaSolarPanel /> Analysis
        </div>

        <div className="flex gap-4 items-center">
          <FaUser /> Profile
        </div>

      </div>

    </div>
  )
}

export default Sidebar;